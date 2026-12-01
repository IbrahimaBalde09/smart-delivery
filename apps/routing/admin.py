from django.contrib import admin

from .models import OptimizationJob, Route, RouteStop


class RouteStopInline(admin.TabularInline):
    model = RouteStop
    extra = 0


@admin.register(OptimizationJob)
class OptimizationJobAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "delivery_date",
        "depot",
        "status",
        "total_distance_km",
        "total_duration_minutes",
        "total_assigned_orders",
        "created_at",
    )
    list_filter = ("status", "delivery_date", "depot")
    search_fields = ("name",)


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = (
        "optimization_job",
        "vehicle",
        "sequence_number",
        "total_distance_km",
        "total_duration_minutes",
        "total_load_kg",
    )
    list_filter = ("optimization_job", "vehicle")
    inlines = [RouteStopInline]