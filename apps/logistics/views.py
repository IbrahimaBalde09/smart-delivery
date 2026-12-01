import csv
from datetime import datetime
from decimal import Decimal
from io import TextIOWrapper

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from apps.routing.models import OptimizationJob
from apps.routing.views import build_kpi_data

from .forms import DepotForm, OrderCSVImportForm, OrderForm, VehicleForm
from .geocoding import geocode_address
from .models import Depot, Order, Vehicle


def dashboard_view(request):
    jobs = OptimizationJob.objects.prefetch_related(
        "routes__stops__order",
        "routes__vehicle",
    ).select_related("depot")

    successful_jobs = jobs.filter(status=OptimizationJob.Status.SUCCESS)

    total_jobs = jobs.count()
    total_successful_jobs = successful_jobs.count()
    total_distance = 0
    total_orders = 0
    total_saved_co2 = 0
    total_saved_cost = 0

    for job in successful_jobs:
        kpi = build_kpi_data(job)
        total_distance += kpi["optimized_distance_km"]
        total_orders += kpi["total_orders"]
        total_saved_co2 += kpi["saved_co2_kg"]
        total_saved_cost += kpi["saved_cost_eur"]

    recent_jobs = jobs.order_by("-created_at")[:5]
    heatmap_points = []

    for order in Order.objects.exclude(latitude__isnull=True).exclude(longitude__isnull=True):
        heatmap_points.append(
            [
                float(order.latitude),
                float(order.longitude),
                0.7,
            ]
        )

    context = {
        "depot_count": Depot.objects.count(),
        "vehicle_count": Vehicle.objects.count(),
        "order_count": Order.objects.count(),
        "pending_order_count": Order.objects.filter(status=Order.Status.PENDING).count(),
        "total_jobs": total_jobs,
        "total_successful_jobs": total_successful_jobs,
        "total_distance": round(total_distance, 2),
        "total_orders": total_orders,
        "total_saved_co2": round(total_saved_co2, 2),
        "total_saved_cost": round(total_saved_cost, 2),
        "recent_jobs": recent_jobs,
        "heatmap_points": heatmap_points,
    }

    return render(request, "logistics/dashboard.html", context)


def depot_list_view(request):
    depots = Depot.objects.all()
    return render(request, "logistics/depot_list.html", {"depots": depots})


def depot_create_view(request):
    if request.method == "POST":
        form = DepotForm(request.POST)

        if form.is_valid():
            depot = form.save(commit=False)

            if depot.latitude is None or depot.longitude is None:
                latitude, longitude = geocode_address(
                    address=depot.address,
                    postal_code=depot.postal_code,
                    city=depot.city,
                    country=depot.country,
                )

                depot.latitude = latitude
                depot.longitude = longitude

            depot.save()

            if depot.latitude and depot.longitude:
                messages.success(request, "Dépôt créé avec géocodage automatique.")
            else:
                messages.warning(
                    request,
                    "Dépôt créé, mais le géocodage automatique a échoué. "
                    "Ajoute latitude et longitude manuellement.",
                )

            return redirect("logistics:depot_list")
    else:
        form = DepotForm()

    return render(
        request,
        "logistics/depot_form.html",
        {"form": form, "title": "Créer un dépôt"},
    )


def vehicle_list_view(request):
    vehicles = Vehicle.objects.select_related("depot").all()
    return render(request, "logistics/vehicle_list.html", {"vehicles": vehicles})


def vehicle_create_view(request):
    if request.method == "POST":
        form = VehicleForm(request.POST)

        if form.is_valid():
            form.save()
            messages.success(request, "Véhicule créé avec succès.")
            return redirect("logistics:vehicle_list")
    else:
        form = VehicleForm()

    return render(
        request,
        "logistics/vehicle_form.html",
        {"form": form, "title": "Créer un véhicule"},
    )


def order_list_view(request):
    orders = Order.objects.select_related("depot").all()
    return render(request, "logistics/order_list.html", {"orders": orders})


def order_detail_view(request, pk):
    order = get_object_or_404(Order, pk=pk)
    return render(request, "logistics/order_detail.html", {"order": order})


def order_create_view(request):
    if request.method == "POST":
        form = OrderForm(request.POST)

        if form.is_valid():
            order = form.save(commit=False)

            if order.latitude is None or order.longitude is None:
                latitude, longitude = geocode_address(
                    address=order.delivery_address,
                    postal_code=order.delivery_postal_code,
                    city=order.delivery_city,
                    country=order.delivery_country,
                )

                order.latitude = latitude
                order.longitude = longitude

            order.save()

            if order.latitude and order.longitude:
                messages.success(request, "Commande créée avec géocodage automatique.")
            else:
                messages.warning(
                    request,
                    "Commande créée, mais le géocodage automatique a échoué. "
                    "Ajoute latitude et longitude manuellement.",
                )

            return redirect("logistics:order_list")
    else:
        form = OrderForm()

    return render(
        request,
        "logistics/order_form.html",
        {"form": form, "title": "Créer une commande"},
    )


def order_import_view(request):
    if request.method == "POST":
        form = OrderCSVImportForm(request.POST, request.FILES)

        if form.is_valid():
            csv_file = request.FILES["csv_file"]

            if not csv_file.name.lower().endswith(".csv"):
                messages.error(request, "Le fichier doit être au format CSV.")
                return redirect("logistics:order_import")

            decoded_file = TextIOWrapper(csv_file.file, encoding="utf-8-sig")
            reader = csv.DictReader(decoded_file)

            created_count = 0
            updated_count = 0
            error_count = 0
            geocoded_count = 0

            for row in reader:
                try:
                    depot = Depot.objects.get(pk=int(row["depot_id"]))

                    latitude = row.get("latitude")
                    longitude = row.get("longitude")

                    if latitude and longitude:
                        latitude = Decimal(latitude)
                        longitude = Decimal(longitude)
                    else:
                        latitude, longitude = geocode_address(
                            address=row["delivery_address"],
                            postal_code=row["delivery_postal_code"],
                            city=row["delivery_city"],
                            country=row.get("delivery_country", "France"),
                        )

                        if latitude and longitude:
                            geocoded_count += 1

                    _, created = Order.objects.update_or_create(
                        reference=row["reference"],
                        defaults={
                            "customer_name": row["customer_name"],
                            "customer_phone": row.get("customer_phone", ""),
                            "delivery_address": row["delivery_address"],
                            "delivery_city": row["delivery_city"],
                            "delivery_postal_code": row["delivery_postal_code"],
                            "delivery_country": row.get("delivery_country", "France"),
                            "latitude": latitude,
                            "longitude": longitude,
                            "demand_kg": Decimal(row["demand_kg"]),
                            "volume_m3": Decimal(row.get("volume_m3", "0")),
                            "service_time_minutes": int(row.get("service_time_minutes", 10)),
                            "delivery_date": datetime.strptime(row["delivery_date"], "%Y-%m-%d").date(),
                            "time_window_start": (
                                datetime.strptime(row["time_window_start"], "%H:%M").time()
                                if row.get("time_window_start")
                                else None
                            ),
                            "time_window_end": (
                                datetime.strptime(row["time_window_end"], "%H:%M").time()
                                if row.get("time_window_end")
                                else None
                            ),
                            "depot": depot,
                            "status": Order.Status.PENDING,
                        },
                    )

                    if created:
                        created_count += 1
                    else:
                        updated_count += 1

                except Exception:
                    error_count += 1

            messages.success(
                request,
                f"Import terminé : {created_count} créée(s), "
                f"{updated_count} mise(s) à jour, "
                f"{geocoded_count} géocodée(s), "
                f"{error_count} erreur(s).",
            )

            return redirect("logistics:order_list")
    else:
        form = OrderCSVImportForm()

    return render(request, "logistics/order_import.html", {"form": form})