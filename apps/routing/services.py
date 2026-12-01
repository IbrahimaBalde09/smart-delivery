"""Orchestration d'une optimisation : données → solveur → ETA probabilistes → base."""

from __future__ import annotations

import logging
import threading
from datetime import time
from decimal import Decimal

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from apps.logistics.models import Order, Vehicle

from . import solver
from .ai import integration
from .ai.risk import LegInput, simulate_route
from .geo import route_geometry, travel_matrix
from .models import OptimizationJob, Route, RouteStop

logger = logging.getLogger(__name__)


def to_seconds(value: time | None) -> int | None:
    if value is None:
        return None
    return value.hour * 3600 + value.minute * 60 + value.second


def to_time(seconds: int | None) -> time | None:
    if seconds is None:
        return None
    seconds = max(0, min(int(seconds), 24 * 3600 - 1))
    return time(seconds // 3600, (seconds % 3600) // 60)


class OptimizationError(Exception):
    """Erreur métier affichée telle quelle à l'utilisateur."""


def _progress(job: OptimizationJob, message: str) -> None:
    job.progress_message = message
    job.save(update_fields=["progress_message"])


def eligible_orders(job: OptimizationJob):
    return list(
        Order.objects.filter(
            delivery_date=job.delivery_date,
            status=Order.Status.PENDING,
            depot=job.depot,
        ).order_by("reference")
    )


def build_problem(job: OptimizationJob, orders, vehicles, matrix, service_minutes=None) -> solver.Problem:
    depot = job.depot
    service_minutes = service_minutes or {}
    return solver.Problem(
        depot_lat=float(depot.latitude),
        depot_lon=float(depot.longitude),
        stops=[
            solver.StopInput(
                id=order.pk,
                lat=float(order.latitude),
                lon=float(order.longitude),
                demand_kg=float(order.demand_kg),
                volume_m3=float(order.volume_m3),
                service_s=int(round(service_minutes.get(order.pk, order.service_time_minutes) * 60)),
                tw_start_s=to_seconds(order.time_window_start),
                tw_end_s=to_seconds(order.time_window_end),
                priority=int(order.priority),
            )
            for order in orders
        ],
        vehicles=[
            solver.VehicleInput(
                id=vehicle.pk,
                capacity_kg=float(vehicle.capacity_kg),
                capacity_m3=float(vehicle.capacity_volume_m3),
                max_stops=int(vehicle.max_stops),
                shift_start_s=to_seconds(vehicle.shift_start),
                shift_end_s=to_seconds(vehicle.shift_end),
                cost_per_km=float(vehicle.cost_per_km),
                fixed_cost=float(vehicle.fixed_cost),
            )
            for vehicle in vehicles
        ],
        distance_m=matrix.distance_m,
        duration_s=matrix.duration_s,
        depot_open_s=to_seconds(depot.opening_time),
        depot_close_s=to_seconds(depot.closing_time),
        objective=job.objective,
        time_limit_s=job.time_limit_seconds,
        driver_cost_per_hour=settings.ROUTING["DRIVER_COST_EUR_PER_HOUR"],
    )


def _drop_reason(order: Order, vehicles) -> str:
    if not order.is_geocoded:
        return "Adresse non géocodée"
    max_kg = max((float(v.capacity_kg) for v in vehicles), default=0)
    if float(order.demand_kg) > max_kg:
        return f"Poids ({order.demand_kg} kg) supérieur à la capacité du plus gros véhicule"
    max_m3 = max((float(v.capacity_volume_m3) for v in vehicles), default=0)
    if max_m3 and float(order.volume_m3) > max_m3:
        return f"Volume ({order.volume_m3} m³) supérieur au plus gros véhicule"
    return "Capacité ou créneaux insuffisants pour la flotte disponible"


def run_optimization_job(job: OptimizationJob) -> OptimizationJob:
    """Exécute l'optimisation de bout en bout. Ne lève pas : l'erreur est stockée."""
    job.status = OptimizationJob.Status.RUNNING
    job.started_at = timezone.now()
    job.error_message = ""
    job.progress_message = "Chargement des commandes et de la flotte"
    job.save()

    try:
        depot = job.depot
        if not depot.is_geocoded:
            raise OptimizationError("Le dépôt n'a pas de coordonnées GPS.")

        all_orders = eligible_orders(job)
        orders = [o for o in all_orders if o.is_geocoded]
        not_geocoded = [o for o in all_orders if not o.is_geocoded]
        vehicles = list(Vehicle.objects.filter(depot=depot, is_available=True))

        if not all_orders:
            raise OptimizationError("Aucune commande à planifier pour cette date et ce dépôt.")
        if not vehicles:
            raise OptimizationError("Aucun véhicule disponible dans ce dépôt.")
        if not orders:
            raise OptimizationError("Aucune commande géocodée : impossible de calculer les trajets.")

        _progress(job, f"Calcul de la matrice routière ({len(orders) + 1} points)")
        locations = [(float(depot.latitude), float(depot.longitude))] + [
            (float(o.latitude), float(o.longitude)) for o in orders
        ]
        matrix = travel_matrix(locations)

        service_minutes = {}
        if job.use_ai:
            _progress(job, "IA : prédiction des temps de service")
            service_minutes = integration.predicted_service_minutes(job, orders, vehicles)

        _progress(job, f"Optimisation OR-Tools ({len(orders)} commandes, {len(vehicles)} véhicules)")
        problem = build_problem(job, orders, vehicles, matrix, service_minutes)
        solution = solver.solve(problem)
        if solution.stats.get("status") == "no_solution" or not solution.routes:
            raise OptimizationError("Aucune tournée réalisable avec les contraintes actuelles.")

        served_ids = {stop.stop_id for route in solution.routes for stop in route.stops}
        baseline = solver.nearest_neighbour_baseline(problem, served_ids)

        _progress(job, "Simulation Monte-Carlo des temps de parcours")
        orders_by_id = {o.pk: o for o in orders}
        vehicles_by_id = {v.pk: v for v in vehicles}
        runs = settings.ROUTING["MONTE_CARLO_RUNS"]
        risks = []
        for planned in solution.routes:
            legs = []
            for stop in planned.stops:
                order = orders_by_id[stop.stop_id]
                legs.append(
                    LegInput(
                        travel_s=stop.travel_s,
                        service_s=int(round(service_minutes.get(order.pk, order.service_time_minutes) * 60)),
                        tw_start_s=to_seconds(order.time_window_start),
                        tw_end_s=to_seconds(order.time_window_end) or problem.depot_close_s,
                    )
                )
            risks.append(simulate_route(planned.start_s, legs, planned.return_travel_s, runs=runs, seed=planned.vehicle_id))

        _progress(job, "Calcul des tracés routiers")
        geometries = []
        for planned in solution.routes:
            waypoints = [locations[0]] + [
                (float(orders_by_id[s.stop_id].latitude), float(orders_by_id[s.stop_id].longitude))
                for s in planned.stops
            ] + [locations[0]]
            geometries.append(route_geometry(waypoints))

        ml = {}
        if job.use_ai:
            _progress(job, "IA : prédiction des retards et des échecs")
            ml = integration.stop_predictions(job, solution, orders_by_id, vehicles_by_id)

        _progress(job, "Enregistrement des tournées")
        co2_total = 0.0
        with transaction.atomic():
            Route.objects.filter(optimization_job=job).delete()
            planned_order_ids = []
            for number, (planned, risk, geometry) in enumerate(zip(solution.routes, risks, geometries), start=1):
                vehicle = vehicles_by_id[planned.vehicle_id]
                co2_total += planned.distance_m / 1000 * vehicle.co2_g_per_km / 1000
                route = Route.objects.create(
                    optimization_job=job,
                    vehicle=vehicle,
                    sequence_number=number,
                    total_distance_km=Decimal(planned.distance_m / 1000).quantize(Decimal("0.01")),
                    total_duration_minutes=round(planned.duration_s / 60),
                    total_load_kg=Decimal(str(planned.load_kg)),
                    total_volume_m3=Decimal(str(planned.volume_m3)),
                    total_cost_eur=Decimal(str(planned.cost_eur)),
                    start_time=to_time(planned.start_s),
                    end_time=to_time(planned.end_s),
                    load_utilization=round(planned.load_kg / float(vehicle.capacity_kg), 4) if vehicle.capacity_kg else 0,
                    on_time_rate=round(risk.on_time_rate, 4),
                    return_p90=to_time(risk.return_p90_s),
                    geometry=geometry,
                )
                RouteStop.objects.bulk_create(
                    [
                        RouteStop(
                            route=route,
                            order_id=stop.stop_id,
                            stop_number=i,
                            estimated_arrival_time=to_time(stop.arrival_s),
                            estimated_departure_time=to_time(stop.departure_s),
                            wait_minutes=round(stop.wait_s / 60),
                            distance_from_previous_km=Decimal(stop.distance_from_previous_m / 1000).quantize(Decimal("0.01")),
                            load_after_kg=Decimal(str(stop.load_after_kg)),
                            on_time_probability=round(risk.on_time_probability[i - 1], 4),
                            arrival_p90=to_time(risk.arrival_p90_s[i - 1]),
                            **ml.get((planned.vehicle_id, stop.stop_id), {}),
                        )
                        for i, stop in enumerate(planned.stops, start=1)
                    ]
                )
                planned_order_ids.extend(stop.stop_id for stop in planned.stops)

            Order.objects.filter(pk__in=planned_order_ids).update(status=Order.Status.PLANNED)

            unassigned = [
                {"id": o.pk, "reference": o.reference, "reason": "Adresse non géocodée"} for o in not_geocoded
            ] + [
                {
                    "id": oid,
                    "reference": orders_by_id[oid].reference,
                    "reason": _drop_reason(orders_by_id[oid], vehicles),
                }
                for oid in solution.dropped
            ]

            served_stops = sum(len(r.stops) for r in solution.routes)
            weighted_on_time = sum(r.on_time_rate * len(p.stops) for r, p in zip(risks, solution.routes))

            job.total_distance_km = Decimal(solution.distance_m / 1000).quantize(Decimal("0.01"))
            job.total_duration_minutes = round(sum(r.duration_s for r in solution.routes) / 60)
            job.total_assigned_orders = served_stops
            job.total_cost_eur = Decimal(str(solution.cost_eur))
            job.total_co2_kg = Decimal(co2_total).quantize(Decimal("0.01"))
            job.baseline_distance_km = Decimal(baseline.distance_m / 1000).quantize(Decimal("0.01"))
            job.baseline_cost_eur = Decimal(str(baseline.cost_eur))
            job.baseline_vehicles = len(baseline.routes)
            job.on_time_rate = round(weighted_on_time / served_stops, 4) if served_stops else None
            job.expected_late = round(sum(v["ml_late_probability"] for v in ml.values()), 2) if ml else None
            job.expected_failures = round(sum(v["ml_failure_probability"] for v in ml.values()), 2) if ml else None
            job.matrix_source = matrix.source
            job.unassigned = unassigned
            job.solver_stats = {**solution.stats, "ai_service_times": bool(service_minutes)}
            job.status = OptimizationJob.Status.SUCCESS
            job.progress_message = ""
            job.finished_at = timezone.now()
            job.save()

    except OptimizationError as error:
        _fail(job, str(error))
    except Exception as error:  # pragma: no cover - filet de sécurité
        logger.exception("Optimisation %s en échec", job.pk)
        _fail(job, f"Erreur inattendue : {error}")

    return job


def _fail(job: OptimizationJob, message: str) -> None:
    job.status = OptimizationJob.Status.FAILED
    job.error_message = message
    job.progress_message = ""
    job.finished_at = timezone.now()
    job.save()


# ---------------------------------------------------------------------------
# Lancement asynchrone
# ---------------------------------------------------------------------------

def _run_in_thread(job_id: int) -> None:
    close_old_connections()
    try:
        run_optimization_job(OptimizationJob.objects.select_related("depot").get(pk=job_id))
    finally:
        close_old_connections()


def launch(job: OptimizationJob) -> None:
    """Lance l'optimisation : synchrone (tests), Celery si configuré, sinon thread."""
    if settings.ROUTING_RUN_SYNC:
        run_optimization_job(job)
        return
    if settings.CELERY_BROKER_URL:
        from .tasks import launch_optimization_job

        transaction.on_commit(lambda: launch_optimization_job.delay(job.pk))
        return
    transaction.on_commit(
        lambda: threading.Thread(target=_run_in_thread, args=(job.pk,), daemon=True, name=f"opt-{job.pk}").start()
    )


def reset_job_orders(job: OptimizationJob) -> int:
    order_ids = RouteStop.objects.filter(route__optimization_job=job).values_list("order_id", flat=True)
    return Order.objects.filter(pk__in=list(order_ids), status=Order.Status.PLANNED).update(
        status=Order.Status.PENDING
    )
