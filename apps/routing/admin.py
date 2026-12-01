from django.contrib import admin

from .models import OptimizationJob, Route, RouteStop


class RouteStopInline(admin.TabularInline):
    model = RouteStop
    extra = 0
    raw_id_fields = ("order",)


class RouteInline(admin.TabularInline):
    model = Route
    extra = 0
    fields = ("sequence_number", "vehicle", "total_distance_km", "total_duration_minutes", "total_load_kg", "on_time_rate")
    readonly_fields = fields
    show_change_link = True


@admin.register(OptimizationJob)
class OptimizationJobAdmin(admin.ModelAdmin):
    list_display = ("name", "delivery_date", "depot", "objective", "status", "total_distance_km",
                    "baseline_distance_km", "total_assigned_orders", "created_at")
    list_filter = ("status", "objective", "depot")
    search_fields = ("name",)
    inlines = [RouteInline]


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ("optimization_job", "vehicle", "sequence_number", "total_distance_km", "total_duration_minutes", "total_load_kg")
    list_filter = ("vehicle__depot",)
    exclude = ("geometry",)
    inlines = [RouteStopInline]
