from django.contrib import admin

from .models import Customer, DailyWeather, DeliveryOutcome, Depot, Order, Vehicle


@admin.register(Depot)
class DepotAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "country", "is_active", "created_at")
    search_fields = ("name", "city", "postal_code")
    list_filter = ("is_active", "country")


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "registration_number",
        "capacity_kg",
        "capacity_volume_m3",
        "max_stops",
        "kind",
        "depot",
        "is_available",
    )
    search_fields = ("name", "registration_number")
    list_filter = ("is_available", "depot")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "customer_name",
        "delivery_city",
        "delivery_date",
        "demand_kg",
        "status",
        "depot",
    )
    search_fields = ("reference", "customer_name", "delivery_address")
    list_filter = ("status", "delivery_date", "depot")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "segment", "postal_code", "city", "depot")
    search_fields = ("code", "name", "postal_code")
    list_filter = ("depot", "segment")


@admin.register(DeliveryOutcome)
class DeliveryOutcomeAdmin(admin.ModelAdmin):
    list_display = ("order", "planned_arrival", "actual_arrival", "delay_minutes", "is_late", "failed", "failure_reason")
    list_filter = ("is_late", "failed", "failure_reason", "vehicle_kind")
    raw_id_fields = ("order",)


@admin.register(DailyWeather)
class DailyWeatherAdmin(admin.ModelAdmin):
    list_display = ("depot", "date", "rain_mm", "source")
    list_filter = ("depot", "source")
