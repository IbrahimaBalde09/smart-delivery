import csv
from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.db.models import Avg, Count, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.logistics.models import Depot, Order, Vehicle

from . import navigation
from .ai.forecasting import forecast
from .forms import OptimizationLaunchForm
from .models import OptimizationJob, Route, RouteStop
from .services import launch, reset_job_orders

ROUTE_COLORS = [
    "#4f46e5", "#0d9488", "#ea580c", "#db2777", "#2563eb",
    "#65a30d", "#9333ea", "#0891b2", "#ca8a04", "#dc2626",
]


def route_color(index: int) -> str:
    return ROUTE_COLORS[index % len(ROUTE_COLORS)]


def _coords(obj, lat="latitude", lon="longitude"):
    a, b = getattr(obj, lat), getattr(obj, lon)
    return (float(a), float(b)) if a is not None and b is not None else None


# ---------------------------------------------------------------------------
# Tableau de bord
# ---------------------------------------------------------------------------

def dashboard_view(request):
    today = date.today()
    since = today - timedelta(days=30)
    recent_success = OptimizationJob.objects.filter(status=OptimizationJob.Status.SUCCESS, created_at__date__gte=since)

    agg = recent_success.aggregate(
        km=Sum("total_distance_km"),
        baseline_km=Sum("baseline_distance_km"),
        cost=Sum("total_cost_eur"),
        baseline_cost=Sum("baseline_cost_eur"),
        co2=Sum("total_co2_kg"),
        on_time=Avg("on_time_rate"),
        orders=Sum("total_assigned_orders"),
    )
    saved_km = max(0.0, float(agg["baseline_km"] or 0) - float(agg["km"] or 0))
    saved_cost = max(0.0, float(agg["baseline_cost"] or 0) - float(agg["cost"] or 0))
    utilization = Route.objects.filter(optimization_job__in=recent_success).aggregate(u=Avg("load_utilization"))["u"]

    today_orders = Order.objects.filter(delivery_date=today).exclude(status=Order.Status.CANCELLED)
    depots = Depot.objects.filter(is_active=True).annotate(
        pending_today=Count("orders", filter=Q(orders__delivery_date=today, orders__status=Order.Status.PENDING), distinct=True),
        planned_today=Count("orders", filter=Q(orders__delivery_date=today, orders__status=Order.Status.PLANNED), distinct=True),
        fleet=Count("vehicles", filter=Q(vehicles__is_available=True), distinct=True),
    )

    map_data = {
        "depots": [
            {"name": d.name, "lat": c[0], "lon": c[1], "pending": d.pending_today}
            for d in depots if (c := _coords(d))
        ],
        "orders": [
            {"ref": o.reference, "client": o.customer_name, "lat": c[0], "lon": c[1], "status": o.status, "kg": float(o.demand_kg)}
            for o in today_orders.only("reference", "customer_name", "latitude", "longitude", "status", "demand_kg")
            if (c := _coords(o))
        ],
    }

    demand = forecast(None)
    chart = {"ready": demand["ready"], "history": demand.get("history", {}), "forecast": demand.get("forecast", [])}

    # IA : volume attendu demain par dépôt et arrêts à risque des tournées du jour
    from .ai import registry
    from .ai.stop_models import FAILURE_ALERT, LATE_ALERT

    tomorrow = today + timedelta(days=1)
    ai_tomorrow = []
    if registry.is_ready("propensity"):
        from .ai.anticipation import anticipation

        for depot in depots:
            result = anticipation(depot, tomorrow)
            if result:
                ai_tomorrow.append({"depot": depot, "booked": result["booked"], "extra": result["expected_extra"],
                                    "total": result["expected_total"]})
    risky_today = (
        RouteStop.objects.filter(
            route__optimization_job__delivery_date=today,
            route__optimization_job__status=OptimizationJob.Status.SUCCESS,
        )
        .filter(Q(ml_failure_probability__gte=FAILURE_ALERT) | Q(ml_late_probability__gte=LATE_ALERT))
        .count()
    )

    context = {
        "today": today,
        "kpi": {
            "pending_today": today_orders.filter(status=Order.Status.PENDING).count(),
            "planned_today": today_orders.filter(status=Order.Status.PLANNED).count(),
            "kg_today": float(today_orders.aggregate(s=Sum("demand_kg"))["s"] or 0),
            "vehicles": Vehicle.objects.filter(is_available=True).count(),
            "saved_km": round(saved_km, 1),
            "saved_pct": round(100 * saved_km / float(agg["baseline_km"]), 1) if agg["baseline_km"] else 0,
            "saved_cost": round(saved_cost),
            "co2": float(agg["co2"] or 0),
            "on_time": round(100 * agg["on_time"], 1) if agg["on_time"] is not None else None,
            "utilization": round(100 * utilization, 1) if utilization is not None else None,
            "orders_30d": agg["orders"] or 0,
            "next_forecast": demand["forecast"][1] if demand.get("ready") else None,
        },
        "depots": depots,
        "recent_jobs": OptimizationJob.objects.select_related("depot")[:6],
        "map_data": map_data,
        "chart": chart,
        "ai_tomorrow": ai_tomorrow,
        "tomorrow": tomorrow,
        "risky_today": risky_today,
        "ai_ready": registry.is_ready("late", "failure"),
    }
    return render(request, "dashboard.html", context)


# ---------------------------------------------------------------------------
# Optimisations
# ---------------------------------------------------------------------------

def optimization_job_list_view(request):
    jobs = OptimizationJob.objects.select_related("depot").annotate(route_count=Count("routes"))
    status = request.GET.get("status")
    if status:
        jobs = jobs.filter(status=status)
    return render(
        request,
        "routing/job_list.html",
        {
            "jobs": jobs[:100],
            "statuses": OptimizationJob.Status.choices,
            "selected_status": status,
            "has_running": jobs.filter(status__in=["pending", "running"]).exists(),
        },
    )


def optimization_job_create_view(request):
    initial = {}
    if request.GET.get("depot"):
        initial["depot"] = request.GET["depot"]
    if request.GET.get("date"):
        initial["delivery_date"] = request.GET["date"]
    form = OptimizationLaunchForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        job = form.save()
        launch(job)
        return redirect("routing:optimization_job_detail", pk=job.pk)

    pending = (
        Order.objects.filter(status=Order.Status.PENDING, delivery_date__gte=date.today())
        .values("depot_id", "delivery_date")
        .annotate(n=Count("id"), kg=Sum("demand_kg"))
    )
    availability = {}
    for row in pending:
        availability.setdefault(str(row["depot_id"]), {})[row["delivery_date"].isoformat()] = {
            "orders": row["n"], "kg": float(row["kg"] or 0),
        }
    fleet = {
        str(row["depot_id"]): {"vehicles": row["n"], "kg": float(row["kg"] or 0)}
        for row in Vehicle.objects.filter(is_available=True).values("depot_id").annotate(n=Count("id"), kg=Sum("capacity_kg"))
    }
    return render(
        request,
        "routing/job_form.html",
        {"form": form, "availability": availability, "fleet": fleet},
    )


def _timeline(routes):
    """Positions (en %) des blocs du diagramme de Gantt."""
    starts = [r.start_time for r in routes if r.start_time]
    ends = [r.end_time for r in routes if r.end_time]
    if not starts or not ends:
        return None
    first = min(t.hour for t in starts)
    last = max(t.hour + (1 if t.minute else 0) for t in ends)
    last = max(last, first + 1)
    span = (last - first) * 60

    def pct(t):
        return round(100 * ((t.hour - first) * 60 + t.minute) / span, 2)

    rows = []
    for route in routes:
        blocks = []
        for stop in route.stops.all():
            if not stop.estimated_arrival_time:
                continue
            left = pct(stop.estimated_arrival_time)
            width = max(0.6, pct(stop.estimated_departure_time) - left) if stop.estimated_departure_time else 0.8
            if stop.wait_minutes:
                wait_width = round(100 * stop.wait_minutes / span, 2)
                blocks.append({"kind": "wait", "left": round(left - wait_width, 2), "width": wait_width,
                               "title": f"Attente {stop.wait_minutes} min avant {stop.order.reference}"})
            blocks.append({
                "kind": "stop", "left": left, "width": width, "risk": stop.risk_level,
                "title": f"#{stop.stop_number} {stop.order.reference} · {stop.estimated_arrival_time:%H:%M}",
            })
        rows.append({
            "route": route,
            "left": pct(route.start_time) if route.start_time else 0,
            "width": (pct(route.end_time) - pct(route.start_time)) if route.start_time and route.end_time else 0,
            "blocks": blocks,
        })
    return {"rows": rows, "hours": list(range(first, last + 1)), "hour_width": round(100 / (last - first), 3)}


def _minutes_between(start, end):
    if not start or not end:
        return 0
    return (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)


def _hm(t):
    return t.strftime("%H:%M") if t else "—"


def _trip_summary(job, route):
    """Résumé d'un trajet pour le panneau de la carte : départ, arrivée, horaires, temps, véhicule."""
    stops = list(route.stops.all())
    on_site = sum(_minutes_between(s.estimated_arrival_time, s.estimated_departure_time) for s in stops)
    waiting = sum(s.wait_minutes for s in stops)
    total = route.total_duration_minutes or _minutes_between(route.start_time, route.end_time)
    driving = max(0, total - on_site - waiting)
    last = stops[-1] if stops else None
    vehicle = route.vehicle
    return {
        "vehicle": vehicle.name,
        "registration": vehicle.registration_number,
        "kind": vehicle.get_kind_display(),
        "capacity_kg": float(vehicle.capacity_kg),
        "depot": job.depot.name,
        "depot_address": f"{job.depot.address}, {job.depot.city}",
        "start": _hm(route.start_time),
        "end": _hm(route.end_time),
        "end_p90": _hm(route.return_p90),
        "first_eta": _hm(stops[0].estimated_arrival_time) if stops else "—",
        "last_stop": {
            "client": last.order.customer_name,
            "address": f"{last.order.delivery_address}, {last.order.delivery_city}",
            "eta": _hm(last.estimated_arrival_time),
        } if last else None,
        "stops": len(stops),
        "total_minutes": total,
        "driving_minutes": driving,
        "on_site_minutes": on_site,
        "waiting_minutes": waiting,
        "distance_km": float(route.total_distance_km),
        "load_kg": float(route.total_load_kg),
        "utilization": route.load_utilization,
        "cost_eur": float(route.total_cost_eur),
        "on_time": route.on_time_rate,
        "sheet_url": reverse("routing:route_sheet", args=[job.pk, route.sequence_number]),
    }


def _ai_alerts(routes):
    """Arrêts au risque nettement supérieur à la normale, du plus au moins risqué."""
    from .ai.stop_models import FAILURE_ALERT, LATE_ALERT

    alerts = []
    for route in routes:
        for stop in route.stops.all():
            stop.route_color = getattr(route, "color", "#4f46e5")
            if stop.ml_failure_probability is None:
                continue
            if stop.ml_failure_probability >= FAILURE_ALERT or stop.ml_late_probability >= LATE_ALERT:
                alerts.append(stop)
    return sorted(alerts, key=lambda s: max(s.ml_failure_probability, s.ml_late_probability), reverse=True)


def optimization_job_detail_view(request, pk):
    job = get_object_or_404(
        OptimizationJob.objects.select_related("depot").prefetch_related("routes__stops__order", "routes__vehicle"),
        pk=pk,
    )
    routes = list(job.routes.all())
    for index, route in enumerate(routes):
        route.color = route_color(index)

    depot_coords = _coords(job.depot) or (46.6, 2.4)
    map_data = {
        "depot": {"name": job.depot.name, "lat": depot_coords[0], "lon": depot_coords[1]},
        "routes": [
            {
                "id": route.sequence_number,
                "vehicle": route.vehicle.name,
                "color": route.color,
                "geometry": route.geometry,
                "distance": float(route.total_distance_km),
                "trip": _trip_summary(job, route),
                "stops": [
                    {
                        "n": stop.stop_number,
                        "ref": stop.order.reference,
                        "client": stop.order.customer_name,
                        "address": f"{stop.order.delivery_address}, {stop.order.delivery_city}",
                        "lat": float(stop.order.latitude),
                        "lon": float(stop.order.longitude),
                        "eta": stop.estimated_arrival_time.strftime("%H:%M") if stop.estimated_arrival_time else "",
                        "window": stop.order.time_window_label,
                        "p": stop.on_time_probability,
                    }
                    for stop in route.stops.all()
                    if stop.order.latitude is not None
                ],
            }
            for route in routes
        ],
        "unassigned": [
            {"ref": o.reference, "lat": float(o.latitude), "lon": float(o.longitude)}
            for o in Order.objects.filter(pk__in=[u["id"] for u in job.unassigned], latitude__isnull=False)
        ],
    }

    vehicles_available = Vehicle.objects.filter(depot=job.depot, is_available=True).count()
    avg_util = sum(r.load_utilization for r in routes) / len(routes) if routes else 0
    co2_factor = settings.ROUTING["CO2_KG_PER_KM"]

    return render(
        request,
        "routing/job_detail.html",
        {
            "job": job,
            "routes": routes,
            "map_data": map_data,
            "timeline": _timeline(routes),
            "vehicles_available": vehicles_available,
            "avg_utilization": round(avg_util * 100, 1),
            "saved_co2": round(job.saved_distance_km * co2_factor, 1),
            "total_orders": job.total_assigned_orders + len(job.unassigned or []),
            "ai_alerts": _ai_alerts(routes),
        },
    )


def optimization_job_status_view(request, pk):
    job = get_object_or_404(OptimizationJob, pk=pk)
    return JsonResponse(
        {
            "id": job.pk,
            "status": job.status,
            "status_label": job.get_status_display(),
            "progress": job.progress_message,
            "finished": job.is_finished,
            "error": job.error_message,
        }
    )


def optimization_job_risk_view(request, pk):
    job = get_object_or_404(
        OptimizationJob.objects.select_related("depot").prefetch_related("routes__stops__order", "routes__vehicle"),
        pk=pk,
    )
    routes = list(job.routes.all())
    stops = []
    for index, route in enumerate(routes):
        route.color = route_color(index)
        route.overtime = bool(route.return_p90 and route.return_p90 > route.vehicle.shift_end)
        for stop in route.stops.all():
            stop.route_color = route.color
            stop.route_number = route.sequence_number
            stops.append(stop)
    at_risk = sorted((s for s in stops if s.on_time_probability is not None and s.on_time_probability < 0.9),
                     key=lambda s: s.on_time_probability)
    ai_stops = sorted(
        (s for s in stops if s.ml_failure_probability is not None),
        key=lambda s: max(s.ml_failure_probability, s.ml_late_probability), reverse=True,
    )
    chart = {
        "labels": [r.vehicle.name for r in routes],
        "on_time": [round((r.on_time_rate or 0) * 100, 1) for r in routes],
        "colors": [r.color for r in routes],
    }
    return render(
        request,
        "routing/job_risk.html",
        {
            "job": job,
            "routes": routes,
            "at_risk": at_risk,
            "ai_stops": ai_stops,
            "chart": chart,
            "runs": settings.ROUTING["MONTE_CARLO_RUNS"],
        },
    )


def route_sheet_view(request, pk, number):
    route = get_object_or_404(
        Route.objects.select_related("vehicle", "optimization_job__depot").prefetch_related("stops__order"),
        optimization_job_id=pk,
        sequence_number=number,
    )
    from apps.accounts.roles import DRIVER

    is_driver = getattr(request, "role", None) == DRIVER
    if is_driver and route.vehicle.driver_id != request.user.id:
        return render(request, "403.html", {"reason": "Cette feuille de route concerne un autre véhicule."}, status=403)
    job = route.optimization_job
    depot = job.depot
    stops = [s for s in route.stops.all() if s.order.latitude is not None]
    depot_pos = _coords(depot)
    points = [depot_pos] + [_coords(s.order) for s in stops] + [depot_pos]
    legs = navigation.turn_by_turn(points) if depot_pos else None
    color = route_color(route.sequence_number - 1)

    def full_address(order):
        return f"{order.delivery_address}, {order.delivery_postal_code} {order.delivery_city}"

    rows, previous_departure, previous_label = [], route.start_time, depot.name
    for i, stop in enumerate(stops):
        order = stop.order
        leg = legs[i] if legs else None
        arrival = stop.estimated_arrival_time
        margin = _minutes_between(arrival, order.time_window_end) if order.time_window_end and arrival else None
        rows.append({
            "stop": stop,
            "address": full_address(order),
            "leg": leg,
            "leg_minutes": round(leg["duration_s"] / 60) if leg else None,
            "leg_km": (leg["distance_m"] / 1000) if leg else float(stop.distance_from_previous_km),
            "leave_at": previous_departure,
            "from_label": previous_label,
            "margin": margin,
            "gmaps": navigation.google_maps_url(points[i], points[i + 1]),
            "waze": navigation.waze_url(points[i + 1]),
        })
        previous_departure, previous_label = stop.estimated_departure_time, order.customer_name

    back = legs[-1] if legs else None
    map_data = {
        "color": color,
        "depot": {"name": depot.name, "address": f"{depot.address}, {depot.postal_code} {depot.city}",
                  "lat": depot_pos[0], "lon": depot_pos[1]} if depot_pos else None,
        "geometry": route.geometry,
        "legs": [leg["geometry"] for leg in legs] if legs else [],
        "stops": [
            {"n": r["stop"].stop_number, "lat": float(r["stop"].order.latitude), "lon": float(r["stop"].order.longitude),
             "client": r["stop"].order.customer_name, "address": r["address"],
             "eta": _hm(r["stop"].estimated_arrival_time)}
            for r in rows
        ],
    }
    return render(
        request,
        "routing/route_sheet.html",
        {
            "route": route,
            "job": job,
            "rows": rows,
            "color": color,
            "back": {
                "leg": back,
                "minutes": round(back["duration_s"] / 60) if back else None,
                "km": back["distance_m"] / 1000 if back else None,
                "gmaps": navigation.google_maps_url(points[-2], points[-1]) if depot_pos and len(points) > 2 else None,
            },
            "guidance": bool(legs),
            "back_url": reverse("accounts:my_routes") if is_driver else reverse("routing:optimization_job_detail", args=[job.pk]),
            "back_label": "Mes tournées" if is_driver else "Retour à la tournée",
            "full_route_links": navigation.google_maps_segments(points) if depot_pos else [],
            "map_data": map_data,
        },
    )


@require_POST
def optimization_job_reset_orders_view(request, pk):
    job = get_object_or_404(OptimizationJob, pk=pk)
    count = reset_job_orders(job)
    messages.success(request, f"{count} commande(s) remise(s) à planifier.")
    return redirect("routing:optimization_job_detail", pk=job.pk)


@require_POST
def optimization_job_rerun_view(request, pk):
    old = get_object_or_404(OptimizationJob, pk=pk)
    reset_job_orders(old)
    job = OptimizationJob.objects.create(
        name=f"{old.name} (relance)",
        delivery_date=old.delivery_date,
        depot=old.depot,
        objective=request.POST.get("objective") or old.objective,
        time_limit_seconds=old.time_limit_seconds,
        use_ai=old.use_ai,
    )
    launch(job)
    return redirect("routing:optimization_job_detail", pk=job.pk)


@require_POST
def optimization_job_delete_view(request, pk):
    job = get_object_or_404(OptimizationJob, pk=pk)
    reset_job_orders(job)
    job.delete()
    messages.success(request, "Optimisation supprimée, commandes remises à planifier.")
    return redirect("routing:optimization_job_list")


def optimization_job_export_csv_view(request, pk):
    job = get_object_or_404(
        OptimizationJob.objects.select_related("depot").prefetch_related("routes__stops__order", "routes__vehicle"),
        pk=pk,
    )
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="tournees_{job.depot.city}_{job.delivery_date}.csv"'
    response.write("﻿")
    writer = csv.writer(response, delimiter=";")
    writer.writerow([
        "Tournée", "Véhicule", "Arrêt", "Commande", "Client", "Adresse", "Ville", "Créneau",
        "Arrivée prévue", "Départ prévu", "Arrivée P90", "Proba. à l'heure", "Poids (kg)", "Charge après (kg)",
        "Distance depuis précédent (km)",
    ])
    for route in job.routes.all():
        for stop in route.stops.all():
            o = stop.order
            writer.writerow([
                route.sequence_number, route.vehicle.name, stop.stop_number, o.reference, o.customer_name,
                o.delivery_address, o.delivery_city, o.time_window_label,
                f"{stop.estimated_arrival_time:%H:%M}" if stop.estimated_arrival_time else "",
                f"{stop.estimated_departure_time:%H:%M}" if stop.estimated_departure_time else "",
                f"{stop.arrival_p90:%H:%M}" if stop.arrival_p90 else "",
                f"{stop.on_time_probability:.0%}" if stop.on_time_probability is not None else "",
                o.demand_kg, stop.load_after_kg, stop.distance_from_previous_km,
            ])
    return response


def multi_depot_optimization_view(request):
    target = parse_date(request.POST.get("delivery_date") or request.GET.get("date") or "") or date.today()
    depots = Depot.objects.filter(is_active=True).annotate(
        pending=Count("orders", filter=Q(orders__delivery_date=target, orders__status=Order.Status.PENDING), distinct=True),
        fleet=Count("vehicles", filter=Q(vehicles__is_available=True), distinct=True),
    )

    if request.method == "POST":
        objective = request.POST.get("objective") or OptimizationJob.Objective.COST
        launched = 0
        for depot in depots:
            if depot.pending and depot.fleet:
                job = OptimizationJob.objects.create(
                    name=f"{depot.city} · {target:%d/%m/%Y} · multi-dépôts",
                    delivery_date=target,
                    depot=depot,
                    objective=objective,
                    time_limit_seconds=settings.ROUTING["DEFAULT_TIME_LIMIT_S"],
                )
                launch(job)
                launched += 1
        if launched:
            messages.success(request, f"{launched} optimisation(s) lancée(s) en parallèle.")
        else:
            messages.warning(request, "Aucun dépôt n'a à la fois des commandes à planifier et des véhicules disponibles.")
        return redirect("routing:optimization_job_list")

    return render(
        request,
        "routing/multi_depot.html",
        {"depots": depots, "target": target, "objectives": OptimizationJob.Objective.choices},
    )


# ---------------------------------------------------------------------------
# IA : prévision de la demande
# ---------------------------------------------------------------------------

def demand_prediction_view(request):
    depots = Depot.objects.filter(is_active=True)
    depot = None
    if request.GET.get("depot"):
        depot = get_object_or_404(Depot, pk=request.GET["depot"])
    result = forecast(depot)
    return render(
        request,
        "routing/prediction.html",
        {"depots": depots, "depot": depot, "result": result},
    )



# ---------------------------------------------------------------------------
# IA : centre des modèles et commandes à anticiper
# ---------------------------------------------------------------------------

TRAINING_FLAG = "ai-training-running"
def _train_in_background():
    from django.core.cache import cache
    from django.db import close_old_connections

    from .ai.training import train_all

    close_old_connections()
    try:
        train_all()
    finally:
        cache.delete(TRAINING_FLAG)
        close_old_connections()


@require_POST
def ai_retrain_view(request):
    import threading

    from django.core.cache import cache

    if cache.add(TRAINING_FLAG, True, 30 * 60):
        threading.Thread(target=_train_in_background, daemon=True, name="ai-training").start()
        messages.success(request, "Entraînement lancé : les modèles seront à jour dans environ une minute.")
    else:
        messages.warning(request, "Un entraînement est déjà en cours.")
    return redirect("routing:ai_center")


def ai_center_view(request):
    from django.core.cache import cache

    from apps.logistics.models import DeliveryOutcome

    from .models import MLModel

    from django.utils.safestring import mark_safe

    from .ai.plain import MODEL_GUIDE, demand_verdict, verdict

    records = {m.name: m for m in MLModel.objects.all()}
    cards = []
    for name, guide in MODEL_GUIDE.items():
        record = records.get(name)
        v = verdict(name, record.metrics) if record else None
        if v:
            v["sentence"] = mark_safe(v["sentence"])  # texte construit par nous, sans donnée utilisateur
        cards.append({"name": name, "record": record, "guide": guide, "verdict": v})
    outcomes = DeliveryOutcome.objects
    total = outcomes.count()
    demand = forecast(None)
    return render(
        request,
        "routing/ai_center.html",
        {
            "cards": cards,
            "records": records,
            "training": bool(cache.get(TRAINING_FLAG)),
            "history": {
                "deliveries": total,
                "field": outcomes.filter(source="terrain").count(),
                "late_rate": outcomes.filter(is_late=True).count() / total if total else None,
                "failure_rate": outcomes.filter(failed=True).count() / total if total else None,
            },
            "demand": demand,
            "demand_verdict": demand_verdict(demand.get("backtest", {}).get("mape")) if demand.get("ready") else None,
            "charts": {
                name: {
                    "calibration": r.metrics.get("calibration"),
                    "importances": r.details.get("importances", []),
                    "daily": r.metrics.get("daily"),
                }
                for name, r in records.items()
            },
        },
    )


def ai_guide_view(request):
    return render(request, "routing/ai_guide.html")


def anticipation_view(request):
    from .ai.anticipation import anticipation

    depots = Depot.objects.filter(is_active=True)
    depot = get_object_or_404(Depot, pk=request.GET["depot"]) if request.GET.get("depot") else depots.first()
    tomorrow = date.today() + timedelta(days=1)
    target = parse_date(request.GET.get("date") or "") or tomorrow
    target = min(max(target, tomorrow), date.today() + timedelta(days=7))
    result = anticipation(depot, target) if depot else None
    depot_forecast = None
    if depot:
        demand = forecast(depot)
        depot_forecast = next((f for f in demand.get("forecast", []) if f["date"] == target.isoformat()), None)
    return render(
        request,
        "routing/anticipation.html",
        {
            "depots": depots,
            "depot": depot,
            "target": target,
            "result": result,
            "depot_forecast": depot_forecast,
            "days": [date.today() + timedelta(days=k) for k in range(1, 8)],
            "zones_json": [z for z in (result or {}).get("zones", []) if z["lat"] is not None],
        },
    )
