from django.utils import timezone

from apps.logistics.models import Order, Vehicle

from .models import OptimizationJob, Route, RouteStop
from .solver import solve_vrp_ortools
from .ml.demand_forecasting import predict_demand_for_date


def run_optimization_job(job: OptimizationJob):
    job.status = OptimizationJob.Status.RUNNING
    job.started_at = timezone.now()
    job.error_message = ""
    job.save()

    try:
        predicted_orders = predict_demand_for_date(job.delivery_date)
        print(f"Prédiction ML : {predicted_orders} commandes attendues")

        orders = list(
            Order.objects.filter(
                delivery_date=job.delivery_date,
                status=Order.Status.PENDING,
                depot=job.depot,
            )
        )

        vehicles = list(
            Vehicle.objects.filter(
                depot=job.depot,
                is_available=True,
            )
        )

        if not orders:
            raise Exception("Aucune commande à optimiser.")

        if not vehicles:
            raise Exception("Aucun véhicule disponible.")

        routes_data = solve_vrp_ortools(job.depot, orders, vehicles)

        if not routes_data:
            raise Exception("Impossible de générérer des tournées.")

        Route.objects.filter(optimization_job=job).delete()

        total_distance = 0
        total_duration = 0
        total_orders = 0

        for index, route_data in enumerate(routes_data, start=1):
            total_load_kg = sum(
                stop_data["order"].demand_kg
                for stop_data in route_data["orders"]
            )

            route = Route.objects.create(
                optimization_job=job,
                vehicle=route_data["vehicle"],
                sequence_number=index,
                total_distance_km=route_data["distance_km"],
                total_duration_minutes=route_data["duration_minutes"],
                total_load_kg=total_load_kg,
            )

            total_distance += route.total_distance_km
            total_duration += route.total_duration_minutes
            total_orders += len(route_data["orders"])

            for stop_number, stop_data in enumerate(route_data["orders"], start=1):
                order = stop_data["order"]

                RouteStop.objects.create(
                    route=route,
                    order=order,
                    stop_number=stop_number,
                    estimated_arrival_time=stop_data["estimated_arrival_time"],
                    estimated_departure_time=stop_data["estimated_departure_time"],
                )

                order.status = Order.Status.PLANNED
                order.save(update_fields=["status"])

        job.total_distance_km = round(total_distance, 2)
        job.total_duration_minutes = total_duration
        job.total_assigned_orders = total_orders
        job.status = OptimizationJob.Status.SUCCESS
        job.finished_at = timezone.now()
        job.error_message = ""
        job.save()

    except Exception as error:
        job.status = OptimizationJob.Status.FAILED
        job.error_message = str(error)
        job.finished_at = timezone.now()
        job.save()