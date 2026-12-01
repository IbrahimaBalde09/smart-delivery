import mimetypes
from datetime import date

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Max
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.roles import ADMIN, DRIVER, PLANNER
from apps.logistics.models import Depot
from apps.routing import navigation
from apps.routing.models import OptimizationJob, Route, RouteStop
from apps.routing.views import route_color

from . import services


def _role(request):
    return getattr(request, "role", None)


def _route_for_viewer(request, route_id) -> tuple[Route, bool]:
    """(tournée, peut agir). Le chauffeur du véhicule agit ; planificateurs et admins consultent."""
    route = get_object_or_404(
        Route.objects.select_related("vehicle", "optimization_job__depot").prefetch_related("stops__order"),
        pk=route_id,
    )
    is_owner = route.vehicle.driver_id == request.user.id
    if not is_owner and _role(request) not in (PLANNER, ADMIN):
        raise PermissionDenied
    return route, is_owner


# ---------------------------------------------------------------------------
# Chauffeur
# ---------------------------------------------------------------------------

def driver_route_view(request, route_id):
    route, can_act = _route_for_viewer(request, route_id)
    job = route.optimization_job
    depot = job.depot
    depot_pos = (float(depot.latitude), float(depot.longitude)) if depot.is_geocoded else None
    stops = list(route.stops.all())
    previous = depot_pos
    rows = []
    for stop in stops:
        o = stop.order
        pos = (float(o.latitude), float(o.longitude)) if o.latitude is not None else None
        rows.append({
            "stop": stop,
            "address": f"{o.delivery_address}, {o.delivery_postal_code} {o.delivery_city}",
            "gmaps": navigation.google_maps_url(previous, pos) if previous and pos else "",
            "waze": navigation.waze_url(pos) if pos else "",
        })
        previous = pos or previous
    next_row = next((r for r in rows if r["stop"].execution_status in ("pending", "arrived")), None)
    return render(request, "tracking/driver_route.html", {
        "route": route,
        "job": job,
        "rows": rows,
        "next_row": next_row,
        "can_act": can_act,
        "progress": services.progress(route),
        "reasons": services.FAILURE_REASONS,
        "today": timezone.localdate(),
    })


def _json_error(message, status=400):
    return JsonResponse({"ok": False, "error": message}, status=status)


@require_POST
def route_action_view(request, route_id):
    route = get_object_or_404(Route.objects.select_related("vehicle"), pk=route_id)
    services.owned_route(request.user, route)
    action = request.POST.get("action")
    at = services.event_time(request.POST.get("client_time"))
    if action == "start":
        services.start_route(route, at)
    elif action == "finish":
        services.finish_route(route, at)
    elif action == "position":
        if services.record_position(route, request.POST.get("lat"), request.POST.get("lon"),
                                    request.POST.get("accuracy"), at) is None:
            return _json_error("Position invalide.")
    else:
        return _json_error("Action inconnue.")
    route.refresh_from_db()
    return JsonResponse({"ok": True, "progress": services.progress(route)})


@require_POST
def stop_action_view(request, stop_id):
    stop = get_object_or_404(RouteStop.objects.select_related("route__vehicle", "route__optimization_job__depot", "order"),
                             pk=stop_id)
    services.owned_route(request.user, stop.route)
    action = request.POST.get("action")
    at = services.event_time(request.POST.get("client_time"))
    lat, lon = request.POST.get("lat"), request.POST.get("lon")
    try:
        if action == "arrive":
            services.arrive(stop, at, lat, lon)
        elif action == "deliver":
            services.deliver(stop, at, lat, lon, request.POST.get("recipient", ""),
                             request.POST.get("signature"), request.FILES.get("photo"))
        elif action == "fail":
            services.fail(stop, at, request.POST.get("reason", ""), request.POST.get("note", ""), lat, lon,
                          request.FILES.get("photo"))
        else:
            return _json_error("Action inconnue.")
    except ValidationError as error:
        return _json_error(" ".join(error.messages))
    stop.refresh_from_db()
    return JsonResponse({"ok": True, "status": stop.execution_status, "progress": services.progress(stop.route)})


# ---------------------------------------------------------------------------
# Planificateur : suivi en direct
# ---------------------------------------------------------------------------

def _latest_routes(day, depot_id=None):
    """Tournées du dernier plan réussi de chaque dépôt pour la date (les relances remplacent les anciens plans)."""
    jobs = OptimizationJob.objects.filter(delivery_date=day, status=OptimizationJob.Status.SUCCESS)
    if depot_id:
        jobs = jobs.filter(depot_id=depot_id)
    latest = jobs.values("depot_id").annotate(last=Max("created_at"))
    job_ids = [
        jobs.filter(depot_id=row["depot_id"], created_at=row["last"]).values_list("pk", flat=True).first()
        for row in latest
    ]
    return (
        Route.objects.filter(optimization_job_id__in=job_ids)
        .select_related("vehicle__driver", "optimization_job__depot")
        .prefetch_related("stops__order")
        .order_by("optimization_job__depot__name", "sequence_number")
    )


def live_view(request):
    day = parse_date(request.GET.get("date") or "") or timezone.localdate()
    return render(request, "tracking/live.html", {
        "day": day,
        "depots": Depot.objects.filter(is_active=True),
        "depot_id": request.GET.get("depot", ""),
    })


@require_GET
def live_data_view(request):
    day = parse_date(request.GET.get("date") or "") or timezone.localdate()
    now = timezone.now()
    routes = []
    totals = {"routes": 0, "started": 0, "finished": 0, "delivered": 0, "failed": 0, "stops": 0, "late": 0}
    for index, route in enumerate(_latest_routes(day, request.GET.get("depot") or None)):
        stops = list(route.stops.all())
        position = route.positions.first()
        delay = None
        next_stop = None
        for stop in stops:
            if stop.execution_status in ("delivered", "failed") and stop.arrived_at and stop.estimated_arrival_time:
                delay = round((stop.arrived_at - services.planned_datetime(route, stop.estimated_arrival_time)).total_seconds() / 60)
            if next_stop is None and stop.execution_status in ("pending", "arrived"):
                next_stop = stop
        if next_stop and next_stop.execution_status == "pending" and route.started_at and next_stop.estimated_arrival_time:
            overdue = round((now - services.planned_datetime(route, next_stop.estimated_arrival_time)).total_seconds() / 60)
            if overdue > 0:
                delay = max(delay or 0, overdue)
        prog = services.progress(route)
        totals["routes"] += 1
        totals["started"] += route.started_at is not None
        totals["finished"] += route.finished_at is not None
        totals["delivered"] += prog["delivered"]
        totals["failed"] += prog["failed"]
        totals["stops"] += prog["total"]
        totals["late"] += bool(delay and delay > 15)
        driver = route.vehicle.driver
        routes.append({
            "id": route.pk,
            "depot": route.optimization_job.depot.name,
            "number": route.sequence_number,
            "vehicle": route.vehicle.name,
            "plate": route.vehicle.registration_number,
            "driver": (driver.get_full_name() or driver.username) if driver else None,
            "color": route_color(index),
            "geometry": route.geometry,
            "progress": prog,
            "started": timezone.localtime(route.started_at).strftime("%H:%M") if route.started_at else None,
            "finished": timezone.localtime(route.finished_at).strftime("%H:%M") if route.finished_at else None,
            "delay": delay,
            "position": {
                "lat": position.latitude, "lon": position.longitude,
                "at": timezone.localtime(position.recorded_at).strftime("%H:%M"),
                "age_min": round((now - position.recorded_at).total_seconds() / 60),
            } if position else None,
            "next": {
                "n": next_stop.stop_number, "client": next_stop.order.customer_name,
                "eta": next_stop.estimated_arrival_time.strftime("%H:%M") if next_stop.estimated_arrival_time else "",
            } if next_stop else None,
            "stops": [
                {
                    "id": s.pk, "n": s.stop_number, "status": s.execution_status,
                    "lat": float(s.order.latitude), "lon": float(s.order.longitude),
                    "client": s.order.customer_name, "ref": s.order.reference,
                    "eta": s.estimated_arrival_time.strftime("%H:%M") if s.estimated_arrival_time else "",
                    "done_at": timezone.localtime(s.completed_at).strftime("%H:%M") if s.completed_at else "",
                    "reason": services.FAILURE_REASONS.get(s.failure_reason, ""),
                    "signature": bool(s.signature),
                    "photo": bool(s.photo),
                }
                for s in stops if s.order.latitude is not None
            ],
            "sheet_url": reverse("tracking:driver_route", args=[route.pk]),
        })
    return JsonResponse({"day": day.isoformat(), "updated": timezone.localtime(now).strftime("%H:%M:%S"),
                         "totals": totals, "routes": routes})


# ---------------------------------------------------------------------------
# Preuves de livraison (fichiers protégés)
# ---------------------------------------------------------------------------

def proof_view(request, stop_id, kind):
    stop = get_object_or_404(RouteStop.objects.select_related("route__vehicle"), pk=stop_id)
    is_owner = stop.route.vehicle.driver_id == request.user.id
    if not is_owner and _role(request) not in (PLANNER, ADMIN):
        raise PermissionDenied
    field = {"signature": stop.signature, "photo": stop.photo}.get(kind)
    if not field:
        raise Http404
    content_type = mimetypes.guess_type(field.name)[0] or "application/octet-stream"
    response = FileResponse(field.open("rb"), content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
