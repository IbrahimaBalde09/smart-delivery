"""Exécution des tournées sur le terrain : actions du chauffeur, preuves, positions.

Chaque livraison terminée (livrée ou en échec) devient un `DeliveryOutcome` de
source « terrain » : l'IA apprend ainsi à partir des vraies livraisons.
Une commande en échec repasse « à planifier » pour le jour ouvré suivant.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.logistics.models import DailyWeather, DeliveryOutcome, Order
from apps.routing.models import Route, RouteStop, VehiclePosition

MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_SIGNATURE_BYTES = 600 * 1024
MAX_CLIENT_DELAY = timedelta(hours=12)  # actions mises en file hors connexion
FAILURE_REASONS = dict(DeliveryOutcome.FailureReason.choices)
FAILURE_REASONS.pop("", None)
IMAGE_SIGNATURES = {
    b"\xff\xd8\xff": "jpg",
    b"\x89PNG\r\n\x1a\n": "png",
}


# ---------------------------------------------------------------------------
# Contrôles
# ---------------------------------------------------------------------------

def owned_route(user, route: Route) -> Route:
    if route.vehicle.driver_id != user.id:
        raise PermissionDenied("Cette tournée concerne un autre véhicule.")
    return route


def event_time(raw: str | None) -> datetime:
    """Heure de l'action : celle du téléphone si l'action a été mise en file hors connexion
    (bornée aux 12 dernières heures), sinon l'heure du serveur."""
    now = timezone.now()
    if not raw:
        return now
    parsed = parse_datetime(str(raw))
    if parsed is None:
        return now
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    return min(now, max(parsed, now - MAX_CLIENT_DELAY))


def coordinates(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None, None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, None
    return lat, lon


def _image_extension(data: bytes) -> str | None:
    for magic, ext in IMAGE_SIGNATURES.items():
        if data.startswith(magic):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc"):
        return "heic"
    return None


def read_photo(upload) -> tuple[bytes, str] | None:
    if not upload:
        return None
    if upload.size > MAX_PHOTO_BYTES:
        raise ValidationError("Photo trop lourde (8 Mo maximum).")
    data = upload.read()
    ext = _image_extension(data)
    if ext is None:
        raise ValidationError("Le fichier envoyé n'est pas une photo (JPEG, PNG, WebP ou HEIC).")
    return data, ext


def read_signature(data_url: str | None) -> bytes | None:
    if not data_url:
        return None
    prefix = "data:image/png;base64,"
    if not data_url.startswith(prefix):
        raise ValidationError("Signature invalide.")
    try:
        data = base64.b64decode(data_url[len(prefix):], validate=True)
    except (binascii.Error, ValueError):
        raise ValidationError("Signature invalide.")
    if len(data) > MAX_SIGNATURE_BYTES or not data.startswith(b"\x89PNG"):
        raise ValidationError("Signature invalide.")
    return data


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def start_route(route: Route, at: datetime) -> None:
    if not route.started_at:
        route.started_at = at
        route.save(update_fields=["started_at"])


def finish_route(route: Route, at: datetime) -> None:
    if not route.finished_at:
        route.finished_at = at
        route.save(update_fields=["finished_at"])


def record_position(route: Route, lat, lon, accuracy, at: datetime) -> VehiclePosition | None:
    lat, lon = coordinates(lat, lon)
    if lat is None:
        return None
    try:
        accuracy = max(0.0, float(accuracy)) if accuracy not in (None, "") else None
    except (TypeError, ValueError):
        accuracy = None
    return VehiclePosition.objects.create(route=route, latitude=lat, longitude=lon, accuracy_m=accuracy, recorded_at=at)


def arrive(stop: RouteStop, at: datetime, lat=None, lon=None) -> None:
    if stop.execution_status != RouteStop.Execution.PENDING:
        return
    start_route(stop.route, at)
    stop.execution_status = RouteStop.Execution.ARRIVED
    stop.arrived_at = at
    stop.event_lat, stop.event_lon = coordinates(lat, lon)
    stop.save(update_fields=["execution_status", "arrived_at", "event_lat", "event_lon"])


@transaction.atomic
def deliver(stop: RouteStop, at: datetime, lat=None, lon=None, recipient="", signature=None, photo=None) -> None:
    if stop.execution_status in (RouteStop.Execution.DELIVERED, RouteStop.Execution.FAILED):
        return  # action déjà enregistrée (ex. renvoyée par la file hors connexion)
    signature_bytes = read_signature(signature)
    photo_data = read_photo(photo)
    start_route(stop.route, at)
    stop.arrived_at = stop.arrived_at or at
    stop.completed_at = at
    stop.execution_status = RouteStop.Execution.DELIVERED
    stop.recipient_name = (recipient or "")[:120]
    lat, lon = coordinates(lat, lon)
    if lat is not None:
        stop.event_lat, stop.event_lon = lat, lon
    if signature_bytes:
        stop.signature.save(f"signature-{stop.pk}.png", ContentFile(signature_bytes), save=False)
    if photo_data:
        stop.photo.save(f"photo-{stop.pk}.{photo_data[1]}", ContentFile(photo_data[0]), save=False)
    stop.save()
    Order.objects.filter(pk=stop.order_id).update(status=Order.Status.DELIVERED)
    record_outcome(stop, failed=False)


def next_working_day(day):
    day = day + timedelta(days=1)
    while day.weekday() == 6:  # dépôts fermés le dimanche
        day += timedelta(days=1)
    return day


@transaction.atomic
def fail(stop: RouteStop, at: datetime, reason: str, note="", lat=None, lon=None, photo=None) -> None:
    if stop.execution_status in (RouteStop.Execution.DELIVERED, RouteStop.Execution.FAILED):
        return
    if reason not in FAILURE_REASONS:
        raise ValidationError("Choisissez la raison de l'échec.")
    photo_data = read_photo(photo)
    start_route(stop.route, at)
    stop.arrived_at = stop.arrived_at or at
    stop.completed_at = at
    stop.execution_status = RouteStop.Execution.FAILED
    stop.failure_reason = reason
    stop.failure_note = (note or "")[:300]
    lat, lon = coordinates(lat, lon)
    if lat is not None:
        stop.event_lat, stop.event_lon = lat, lon
    if photo_data:
        stop.photo.save(f"photo-{stop.pk}.{photo_data[1]}", ContentFile(photo_data[0]), save=False)
    stop.save()

    # La commande repart « à planifier » pour le prochain jour ouvré.
    order = stop.order
    local_day = timezone.localtime(at).date()
    order.status = Order.Status.PENDING
    order.delivery_date = next_working_day(max(local_day, order.delivery_date))
    trace = f"Échec le {timezone.localtime(at):%d/%m à %H:%M} : {FAILURE_REASONS[reason].lower()}"
    if stop.failure_note:
        trace += f" ({stop.failure_note})"
    order.notes = f"{order.notes}\n{trace}".strip()
    order.save(update_fields=["status", "delivery_date", "notes"])
    record_outcome(stop, failed=True)


# ---------------------------------------------------------------------------
# Historique pour l'IA
# ---------------------------------------------------------------------------

def _minutes(t) -> int | None:
    return None if t is None else t.hour * 60 + t.minute


def record_outcome(stop: RouteStop, failed: bool, source: str = DeliveryOutcome.Source.FIELD) -> DeliveryOutcome:
    route = stop.route
    job = route.optimization_job
    order = stop.order
    arrived_local = timezone.localtime(stop.arrived_at)
    planned = stop.estimated_arrival_time or arrived_local.time()
    actual = arrived_local.time()
    delay = _minutes(actual) - _minutes(planned) + (arrived_local.date() - job.delivery_date).days * 1440
    tw_end = _minutes(order.time_window_end)
    late = delay > 15 or (tw_end is not None and _minutes(actual) > tw_end)
    service = max(0.5, (stop.completed_at - stop.arrived_at).total_seconds() / 60) if stop.completed_at else 0
    rain = DailyWeather.objects.filter(depot=job.depot, date=job.delivery_date).values_list("rain_mm", flat=True).first()
    return DeliveryOutcome.objects.create(
        order=order,
        source=source,
        planned_arrival=planned,
        actual_arrival=actual,
        delay_minutes=int(delay),
        is_late=late,
        failed=failed,
        failure_reason=stop.failure_reason if failed else "",
        actual_service_minutes=round(service, 1),
        stop_rank=stop.stop_number,
        route_stops=route.stops.count(),
        leg_km=float(stop.distance_from_previous_km or 0),
        vehicle_kind=route.vehicle.kind,
        rain_mm=float(rain or 0),
    )


def progress(route: Route) -> dict:
    statuses = list(route.stops.values_list("execution_status", flat=True))
    done = sum(s in (RouteStop.Execution.DELIVERED, RouteStop.Execution.FAILED) for s in statuses)
    return {
        "total": len(statuses),
        "done": done,
        "delivered": statuses.count(RouteStop.Execution.DELIVERED),
        "failed": statuses.count(RouteStop.Execution.FAILED),
        "state": route.execution_state,
    }


def planned_datetime(route: Route, t) -> datetime | None:
    if t is None:
        return None
    return timezone.make_aware(datetime.combine(route.optimization_job.delivery_date, t))
