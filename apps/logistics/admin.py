from django.contrib import admin

from .models import Depot, Vehicle, Order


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