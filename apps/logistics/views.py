import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from io import TextIOWrapper

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import DepotForm, OrderCSVImportForm, OrderForm, VehicleForm
from .geocoding import geocode_address
from .models import Depot, Order, Vehicle


def _geocode(obj, address, postal_code, city, country):
    if obj.latitude is not None and obj.longitude is not None:
        return True
    obj.latitude, obj.longitude = geocode_address(address, postal_code, city, country)
    return obj.latitude is not None


def _form_page(request, form, title, subtitle, back_url, obj=None):
    return render(
        request,
        "form_page.html",
        {"form": form, "title": title, "subtitle": subtitle, "back_url": back_url, "object": obj},
    )


# ---------------------------------------------------------------------------
# Dépôts
# ---------------------------------------------------------------------------

def depot_list_view(request):
    depots = Depot.objects.annotate(
        vehicle_count=Count("vehicles", distinct=True),
        pending_count=Count("orders", filter=Q(orders__status=Order.Status.PENDING), distinct=True),
    )
    return render(request, "logistics/depot_list.html", {"depots": depots})


def depot_form_view(request, pk=None):
    depot = get_object_or_404(Depot, pk=pk) if pk else None
    form = DepotForm(request.POST or None, instance=depot)
    if request.method == "POST" and form.is_valid():
        depot = form.save(commit=False)
        ok = _geocode(depot, depot.address, depot.postal_code, depot.city, depot.country)
        depot.save()
        if ok:
            messages.success(request, f"Dépôt « {depot.name} » enregistré.")
        else:
            messages.warning(request, "Dépôt enregistré, mais le géocodage a échoué : renseignez latitude et longitude.")
        return redirect("logistics:depot_list")
    title = f"Modifier {depot.name}" if depot else "Nouveau dépôt"
    return _form_page(request, form, title, "Point de départ et de retour des tournées.", "logistics:depot_list", depot)


# ---------------------------------------------------------------------------
# Véhicules
# ---------------------------------------------------------------------------

def vehicle_list_view(request):
    vehicles = Vehicle.objects.select_related("depot", "driver")
    depot_id = request.GET.get("depot")
    if depot_id:
        vehicles = vehicles.filter(depot_id=depot_id)
    totals = vehicles.filter(is_available=True).aggregate(kg=Sum("capacity_kg"), m3=Sum("capacity_volume_m3"))
    return render(
        request,
        "logistics/vehicle_list.html",
        {
            "vehicles": vehicles,
            "depots": Depot.objects.all(),
            "selected_depot": depot_id,
            "available_count": vehicles.filter(is_available=True).count(),
            "total_kg": totals["kg"] or 0,
            "total_m3": totals["m3"] or 0,
        },
    )


def vehicle_form_view(request, pk=None):
    vehicle = get_object_or_404(Vehicle, pk=pk) if pk else None
    form = VehicleForm(request.POST or None, instance=vehicle)
    if request.method == "POST" and form.is_valid():
        vehicle = form.save()
        messages.success(request, f"Véhicule « {vehicle.name} » enregistré.")
        return redirect("logistics:vehicle_list")
    title = f"Modifier {vehicle.name}" if vehicle else "Nouveau véhicule"
    return _form_page(request, form, title, "Capacités, horaires et coûts utilisés par l'optimiseur.", "logistics:vehicle_list", vehicle)


@require_POST
def vehicle_toggle_view(request, pk):
    vehicle = get_object_or_404(Vehicle, pk=pk)
    vehicle.is_available = not vehicle.is_available
    vehicle.save(update_fields=["is_available"])
    state = "disponible" if vehicle.is_available else "indisponible"
    messages.success(request, f"{vehicle.name} est maintenant {state}.")
    target = request.POST.get("next") or ""
    # On ne redirige que vers une page de ce site (pas de redirection ouverte).
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        target = "logistics:vehicle_list"
    return redirect(target)


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------

def order_list_view(request):
    orders = Order.objects.select_related("depot")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    depot_id = request.GET.get("depot", "")
    day = parse_date(request.GET.get("date", "") or "")

    if q:
        orders = orders.filter(
            Q(reference__icontains=q) | Q(customer_name__icontains=q) | Q(delivery_city__icontains=q)
            | Q(delivery_address__icontains=q)
        )
    if status:
        orders = orders.filter(status=status)
    if depot_id:
        orders = orders.filter(depot_id=depot_id)
    if day:
        orders = orders.filter(delivery_date=day)
    else:
        orders = orders.order_by("-delivery_date", "reference")

    page = Paginator(orders, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "logistics/order_list.html",
        {
            "page": page,
            "total": page.paginator.count,
            "statuses": Order.Status.choices,
            "depots": Depot.objects.all(),
            "filters": {"q": q, "status": status, "depot": depot_id, "date": day.isoformat() if day else ""},
            "querystring": params.urlencode(),
        },
    )


def order_detail_view(request, pk):
    order = get_object_or_404(Order.objects.select_related("depot"), pk=pk)
    stops = order.route_stops.select_related("route__vehicle", "route__optimization_job").order_by("-route__created_at")
    return render(request, "logistics/order_detail.html", {"order": order, "stops": stops})


def order_form_view(request, pk=None):
    order = get_object_or_404(Order, pk=pk) if pk else None
    form = OrderForm(request.POST or None, instance=order)
    if request.method == "POST" and form.is_valid():
        order = form.save(commit=False)
        ok = _geocode(order, order.delivery_address, order.delivery_postal_code, order.delivery_city, order.delivery_country)
        order.save()
        if ok:
            messages.success(request, f"Commande {order.reference} enregistrée.")
        else:
            messages.warning(request, f"Commande {order.reference} enregistrée, mais non géocodée.")
        return redirect("logistics:order_detail", pk=order.pk)
    title = f"Modifier {order.reference}" if order else "Nouvelle commande"
    return _form_page(request, form, title, "Adresse, créneau et caractéristiques du colis.", "logistics:order_list", order)


CSV_COLUMNS = [
    "reference", "customer_name", "customer_phone", "delivery_address", "delivery_city",
    "delivery_postal_code", "delivery_country", "latitude", "longitude", "demand_kg", "volume_m3",
    "service_time_minutes", "delivery_date", "time_window_start", "time_window_end", "depot_id",
]


def _parse_time(value):
    value = (value or "").strip()
    return datetime.strptime(value, "%H:%M").time() if value else None


def order_import_view(request):
    form = OrderCSVImportForm(request.POST or None, request.FILES or None)
    errors = []
    if request.method == "POST" and form.is_valid():
        upload = request.FILES["csv_file"]
        sample = upload.read(4096).decode("utf-8-sig", errors="ignore")
        upload.seek(0)
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        reader = csv.DictReader(TextIOWrapper(upload.file, encoding="utf-8-sig"), delimiter=delimiter)
        depots = {d.pk: d for d in Depot.objects.all()}
        created = updated = geocoded = 0

        for line, row in enumerate(reader, start=2):
            try:
                depot = depots[int(row["depot_id"])]
                lat, lon = (row.get("latitude") or "").strip(), (row.get("longitude") or "").strip()
                if lat and lon:
                    lat, lon = Decimal(lat), Decimal(lon)
                else:
                    lat, lon = geocode_address(
                        row["delivery_address"], row["delivery_postal_code"], row["delivery_city"],
                        row.get("delivery_country") or "France",
                    )
                    geocoded += lat is not None
                _, was_created = Order.objects.update_or_create(
                    reference=row["reference"].strip(),
                    defaults={
                        "customer_name": row["customer_name"],
                        "customer_phone": row.get("customer_phone", ""),
                        "delivery_address": row["delivery_address"],
                        "delivery_city": row["delivery_city"],
                        "delivery_postal_code": row["delivery_postal_code"],
                        "delivery_country": row.get("delivery_country") or "France",
                        "latitude": lat,
                        "longitude": lon,
                        "demand_kg": Decimal(row["demand_kg"]),
                        "volume_m3": Decimal(row.get("volume_m3") or "0"),
                        "service_time_minutes": int(row.get("service_time_minutes") or 10),
                        "delivery_date": datetime.strptime(row["delivery_date"].strip(), "%Y-%m-%d").date(),
                        "time_window_start": _parse_time(row.get("time_window_start")),
                        "time_window_end": _parse_time(row.get("time_window_end")),
                        "depot": depot,
                        "status": Order.Status.PENDING,
                    },
                )
                created += was_created
                updated += not was_created
            except KeyError as error:
                errors.append(f"Ligne {line} : colonne ou dépôt inconnu ({error}).")
            except (ValueError, InvalidOperation) as error:
                errors.append(f"Ligne {line} : valeur invalide ({error}).")

        level = messages.success if not errors else messages.warning
        level(
            request,
            f"Import terminé : {created} créée(s), {updated} mise(s) à jour, "
            f"{geocoded} géocodée(s), {len(errors)} erreur(s).",
        )
        if not errors:
            return redirect("logistics:order_list")

    return render(
        request,
        "logistics/order_import.html",
        {"form": form, "errors": errors[:50], "columns": CSV_COLUMNS, "depots": Depot.objects.all()},
    )
