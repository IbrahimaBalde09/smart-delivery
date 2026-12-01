from rest_framework import serializers

from apps.logistics.models import Order, Vehicle
from .models import OptimizationJob, Route, RouteStop


class OrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = "__all__"


class VehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vehicle
        fields = "__all__"


class RouteStopSerializer(serializers.ModelSerializer):
    order = OrderSerializer()

    class Meta:
        model = RouteStop
        fields = [
            "stop_number",
            "estimated_arrival_time",
            "estimated_departure_time",
            "order",
        ]


class RouteSerializer(serializers.ModelSerializer):
    stops = RouteStopSerializer(many=True)
    vehicle = VehicleSerializer()

    class Meta:
        model = Route
        fields = [
            "sequence_number",
            "total_distance_km",
            "total_duration_minutes",
            "total_load_kg",
            "vehicle",
            "stops",
        ]


class OptimizationJobSerializer(serializers.ModelSerializer):
    routes = RouteSerializer(many=True)

    class Meta:
        model = OptimizationJob
        fields = [
            "id",
            "name",
            "delivery_date",
            "status",
            "total_distance_km",
            "total_duration_minutes",
            "total_assigned_orders",
            "routes",
        ]