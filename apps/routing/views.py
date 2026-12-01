import csv
from datetime import date, datetime, timedelta

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.logistics.models import Depot, Order, Vehicle

from .forms import OptimizationLaunchForm
from .models import OptimizationJob
from .services import run_optimization_job
from .utils import haversine_distance_km


CO2_KG_PER_KM = 0.18
COST_EUR_PER_KM = 1.25


def dashboard_view(request):
    jobs = OptimizationJob.objects.select_related("depot").order_by("-created_at")
    recent_jobs = jobs[:10]

    total_distance = sum(float(job.total_distance_km or 0) for job in jobs)
    total_co2 = round(total_distance * CO2_KG_PER_KM, 2)

    map_points = {
        "depots": [
            {
                "name": depot.name,
                "city": depot.city,
                "latitude": float(depot.latitude) if depot.latitude else None,
                "longitude": float(depot.longitude) if depot.longitude else None,
            }
            for depot in Depot.objects.all()
        ],
        "orders": [
            {
                "reference": order.reference,
                "customer_name": order.customer_name,
                "city": order.delivery_city,
                "status": order.get_status_display(),
                "latitude": float(order.latitude) if order.latitude else None,
                "longitude": float(order.longitude) if order.longitude else None,
            }
            for order in Order.objects.exclude(latitude__isnull=True).exclude(longitude__isnull=True)[:200]
        ],
    }

    context = {
        "total_orders": Order.objects.count(),
        "pending_orders": Order.objects.filter(status=Order.Status.PENDING).count(),
        "deliveries_today": Order.objects.filter(delivery_date=date.today()).count(),
        "total_jobs": jobs.count(),
        "total_distance": round(total_distance, 2),
        "total_co2": total_co2,
        "total_depots": Depot.objects.filter(is_active=True).count(),
        "total_vehicles": Vehicle.objects.filter(is_available=True).count(),
        "recent_orders": Order.objects.order_by("-created_at")[:8],
        "recent_jobs": recent_jobs,
        "map_points": map_points,
    }

    return render(request, "dashboard.html", context)


def calculate_naive_distance_km(job: OptimizationJob) -> float:
    total_distance = 0

    for route in job.routes.all():
        for stop in route.stops.all():
            order = stop.order

            distance = haversine_distance_km(
                float(job.depot.latitude),
                float(job.depot.longitude),
                float(order.latitude),
                float(order.longitude),
            )

            total_distance += distance * 2

    return round(total_distance, 2)


def build_kpi_data(job: OptimizationJob) -> dict:
    optimized_distance = float(job.total_distance_km or 0)
    naive_distance = calculate_naive_distance_km(job)

    saved_distance = max(0, naive_distance - optimized_distance)
    saved_percentage = (saved_distance / naive_distance) * 100 if naive_distance > 0 else 0

    total_duration = int(job.total_duration_minutes or 0)
    total_orders = int(job.total_assigned_orders or 0)

    return {
        "optimized_distance_km": round(optimized_distance, 2),
        "naive_distance_km": round(naive_distance, 2),
        "saved_distance_km": round(saved_distance, 2),
        "saved_percentage": round(saved_percentage, 2),
        "total_duration_minutes": total_duration,
        "total_orders": total_orders,
        "estimated_co2_kg": round(optimized_distance * CO2_KG_PER_KM, 2),
        "estimated_cost_eur": round(optimized_distance * COST_EUR_PER_KM, 2),
        "saved_co2_kg": round(saved_distance * CO2_KG_PER_KM, 2),
        "saved_cost_eur": round(saved_distance * COST_EUR_PER_KM, 2),
        "co2_factor": CO2_KG_PER_KM,
        "cost_factor": COST_EUR_PER_KM,
    }


def optimization_job_list_view(request):
    jobs = OptimizationJob.objects.select_related("depot").all()
    return render(request, "routing/optimization_job_list.html", {"jobs": jobs})


def optimization_job_detail_view(request, pk):
    job = get_object_or_404(
        OptimizationJob.objects.prefetch_related(
            "routes__stops__order",
            "routes__vehicle",
        ).select_related("depot"),
        pk=pk,
    )

    map_data = {
        "depot": {
            "name": job.depot.name,
            "latitude": float(job.depot.latitude or 0),
            "longitude": float(job.depot.longitude or 0),
        },
        "routes": [],
    }

    for route in job.routes.all():
        route_data = {
            "vehicle": route.vehicle.name,
            "sequence_number": route.sequence_number,
            "distance_km": float(route.total_distance_km),
            "duration_minutes": route.total_duration_minutes,
            "load_kg": float(route.total_load_kg),
            "stops": [],
        }

        for stop in route.stops.all():
            route_data["stops"].append(
                {
                    "stop_number": stop.stop_number,
                    "reference": stop.order.reference,
                    "customer_name": stop.order.customer_name,
                    "latitude": float(stop.order.latitude or 0),
                    "longitude": float(stop.order.longitude or 0),
                    "arrival": stop.estimated_arrival_time.strftime("%H:%M")
                    if stop.estimated_arrival_time
                    else "-",
                    "departure": stop.estimated_departure_time.strftime("%H:%M")
                    if stop.estimated_departure_time
                    else "-",
                }
            )

        map_data["routes"].append(route_data)

    return render(
        request,
        "routing/optimization_job_detail.html",
        {
            "job": job,
            "map_data": map_data,
            "kpi_data": build_kpi_data(job),
        },
    )


def optimization_job_create_view(request):
    if request.method == "POST":
        form = OptimizationLaunchForm(request.POST)

        if form.is_valid():
            job = OptimizationJob.objects.create(
                name=form.cleaned_data["name"],
                delivery_date=form.cleaned_data["delivery_date"],
                depot=form.cleaned_data["depot"],
            )

            run_optimization_job(job)

            messages.success(request, "Job d’optimisation exécuté avec succès.")
            return redirect("routing:optimization_job_detail", pk=job.pk)
    else:
        form = OptimizationLaunchForm()

    return render(
        request,
        "routing/optimization_job_form.html",
        {"form": form, "title": "Lancer une optimisation"},
    )


def optimization_job_reset_orders_view(request, pk):
    job = get_object_or_404(
        OptimizationJob.objects.prefetch_related("routes__stops__order"),
        pk=pk,
    )

    order_ids = []

    for route in job.routes.all():
        for stop in route.stops.all():
            order_ids.append(stop.order_id)

    updated_count = Order.objects.filter(id__in=order_ids).update(
        status=Order.Status.PENDING
    )

    messages.success(request, f"{updated_count} commande(s) remise(s) en attente.")

    return redirect("routing:optimization_job_detail", pk=job.pk)


def optimization_job_rerun_view(request, pk):
    old_job = get_object_or_404(OptimizationJob, pk=pk)

    new_job = OptimizationJob.objects.create(
        name=f"Relance de {old_job.name}",
        delivery_date=old_job.delivery_date,
        depot=old_job.depot,
    )

    run_optimization_job(new_job)

    messages.success(request, "Nouvelle optimisation lancée.")

    return redirect("routing:optimization_job_detail", pk=new_job.pk)


def optimization_job_export_csv_view(request, pk):
    job = get_object_or_404(
        OptimizationJob.objects.prefetch_related(
            "routes__stops__order",
            "routes__vehicle",
        ).select_related("depot"),
        pk=pk,
    )

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="tournees_optimisation_{job.id}.csv"'
    )

    response.write("\ufeff")

    writer = csv.writer(response, delimiter=";")

    writer.writerow(
        [
            "Job",
            "Date de livraison",
            "Dépôt",
            "Véhicule",
            "Route",
            "Arrêt",
            "Commande",
            "Client",
            "Ville",
            "Arrivée estimée",
            "Départ estimé",
            "Distance route",
            "Durée route",
            "Charge route",
        ]
    )

    for route in job.routes.all():
        for stop in route.stops.all():
            writer.writerow(
                [
                    job.name,
                    job.delivery_date,
                    job.depot.name,
                    route.vehicle.name,
                    route.sequence_number,
                    stop.stop_number,
                    stop.order.reference,
                    stop.order.customer_name,
                    stop.order.delivery_city,
                    stop.estimated_arrival_time.strftime("%H:%M")
                    if stop.estimated_arrival_time
                    else "",
                    stop.estimated_departure_time.strftime("%H:%M")
                    if stop.estimated_departure_time
                    else "",
                    route.total_distance_km,
                    route.total_duration_minutes,
                    route.total_load_kg,
                ]
            )

    return response


def add_minutes_to_time(value, minutes):
    if value is None:
        return "-"

    base = datetime.combine(date.today(), value)
    updated = base + timedelta(minutes=minutes)
    return updated.time().strftime("%H:%M")


def optimization_job_simulation_view(request, pk):
    job = get_object_or_404(
        OptimizationJob.objects.prefetch_related(
            "routes__stops__order",
            "routes__vehicle",
        ).select_related("depot"),
        pk=pk,
    )

    simulation_rows = []

    for route in job.routes.all():
        for stop in route.stops.all():
            delay_minutes = (route.sequence_number * 3) + (stop.stop_number * 5)

            planned_arrival = (
                stop.estimated_arrival_time.strftime("%H:%M")
                if stop.estimated_arrival_time
                else "-"
            )

            new_arrival = add_minutes_to_time(
                stop.estimated_arrival_time,
                delay_minutes,
            )

            status = "En retard" if delay_minutes > 10 else "À l’heure"

            simulation_rows.append(
                {
                    "route_number": route.sequence_number,
                    "vehicle": route.vehicle.name,
                    "stop_number": stop.stop_number,
                    "reference": stop.order.reference,
                    "customer": stop.order.customer_name,
                    "planned_arrival": planned_arrival,
                    "delay_minutes": delay_minutes,
                    "new_arrival": new_arrival,
                    "status": status,
                }
            )

    return render(
        request,
        "routing/simulation.html",
        {
            "job": job,
            "simulation_rows": simulation_rows,
        },
    )


def multi_depot_optimization_view(request):
    today = date.today().isoformat()
    results = []

    if request.method == "POST":
        delivery_date_raw = request.POST.get("delivery_date")
        target_date = date.fromisoformat(delivery_date_raw)

        depots = Depot.objects.filter(is_active=True).order_by("city")

        for depot in depots:
            has_orders = Order.objects.filter(
                depot=depot,
                delivery_date=target_date,
                status=Order.Status.PENDING,
                latitude__isnull=False,
                longitude__isnull=False,
            ).exists()

            has_vehicles = Vehicle.objects.filter(
                depot=depot,
                is_available=True,
            ).exists()

            if not has_orders or not has_vehicles:
                continue

            job = OptimizationJob.objects.create(
                name=f"Optimisation multi-dépôts - {depot.city}",
                delivery_date=target_date,
                depot=depot,
            )

            run_optimization_job(job)

            results.append(
                {
                    "depot": depot,
                    "job": job,
                }
            )

        messages.success(
            request,
            f"{len(results)} optimisation(s) multi-dépôts lancée(s).",
        )

    return render(
        request,
        "routing/multi_depot_optimization.html",
        {
            "today": today,
            "results": results,
        },
    )


def demand_prediction_view(request):
    return render(request, "routing/demand_prediction.html")


def api_jobs_list(request):
    return HttpResponse("API jobs")


def api_job_detail(request, pk):
    return HttpResponse(f"API job {pk}")