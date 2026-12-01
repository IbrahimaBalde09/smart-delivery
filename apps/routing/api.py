"""API REST (Django REST Framework) : /api/…"""

from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.response import Response

from apps.logistics.models import Depot, Order, Vehicle

from .ai.forecasting import forecast
from .models import OptimizationJob, Route, RouteStop
from .services import launch


class DepotSerializer(serializers.ModelSerializer):
    class Meta:
        model = Depot
        fields = "__all__"


class VehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vehicle
        fields = "__all__"


class OrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = "__all__"


class RouteStopSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(source="order.reference")
    customer = serializers.CharField(source="order.customer_name")
    latitude = serializers.DecimalField(source="order.latitude", max_digits=9, decimal_places=6)
    longitude = serializers.DecimalField(source="order.longitude", max_digits=9, decimal_places=6)

    class Meta:
        model = RouteStop
        fields = [
            "stop_number", "order", "reference", "customer", "latitude", "longitude",
            "estimated_arrival_time", "estimated_departure_time", "arrival_p90",
            "on_time_probability", "wait_minutes", "load_after_kg", "distance_from_previous_km",
        ]


class RouteSerializer(serializers.ModelSerializer):
    vehicle_name = serializers.CharField(source="vehicle.name")
    stops = RouteStopSerializer(many=True)

    class Meta:
        model = Route
        fields = [
            "sequence_number", "vehicle", "vehicle_name", "total_distance_km", "total_duration_minutes",
            "total_load_kg", "total_volume_m3", "total_cost_eur", "start_time", "end_time",
            "load_utilization", "on_time_rate", "return_p90", "geometry", "stops",
        ]


class JobSerializer(serializers.ModelSerializer):
    saved_percentage = serializers.FloatField(read_only=True)

    class Meta:
        model = OptimizationJob
        fields = [
            "id", "name", "delivery_date", "depot", "objective", "time_limit_seconds", "status",
            "progress_message", "total_distance_km", "total_duration_minutes", "total_assigned_orders",
            "total_cost_eur", "total_co2_kg", "baseline_distance_km", "baseline_cost_eur", "saved_percentage",
            "on_time_rate", "matrix_source", "unassigned", "solver_stats", "error_message",
            "created_at", "started_at", "finished_at",
        ]
        read_only_fields = [f for f in fields if f not in {"name", "delivery_date", "depot", "objective", "time_limit_seconds"}]
        extra_kwargs = {"name": {"required": False}}


class JobDetailSerializer(JobSerializer):
    routes = RouteSerializer(many=True, read_only=True)

    class Meta(JobSerializer.Meta):
        fields = JobSerializer.Meta.fields + ["routes"]


class DepotViewSet(viewsets.ModelViewSet):
    queryset = Depot.objects.all()
    serializer_class = DepotSerializer


class VehicleViewSet(viewsets.ModelViewSet):
    queryset = Vehicle.objects.select_related("depot")
    serializer_class = VehicleSerializer


class OrderViewSet(viewsets.ModelViewSet):
    serializer_class = OrderSerializer

    def get_queryset(self):
        qs = Order.objects.all()
        params = self.request.query_params
        for field, lookup in (("depot", "depot_id"), ("status", "status"), ("date", "delivery_date")):
            if params.get(field):
                qs = qs.filter(**{lookup: params[field]})
        return qs


class JobViewSet(
    mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet
):
    """Créer un job lance l'optimisation en arrière-plan ; suivre son état via /status/."""

    queryset = OptimizationJob.objects.select_related("depot").prefetch_related("routes__stops__order", "routes__vehicle")

    def get_serializer_class(self):
        return JobDetailSerializer if self.action == "retrieve" else JobSerializer

    def perform_create(self, serializer):
        data = serializer.validated_data
        name = data.get("name") or f"API · {data['depot'].city} · {data['delivery_date']}"
        job = serializer.save(name=name)
        launch(job)

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        response.status_code = status.HTTP_202_ACCEPTED
        return response

    @action(detail=True)
    def status(self, request, pk=None):
        job = self.get_object()
        return Response({"id": job.pk, "status": job.status, "progress": job.progress_message, "error": job.error_message})


@api_view(["GET"])
def forecast_api(request):
    depot = get_object_or_404(Depot, pk=request.query_params["depot"]) if request.query_params.get("depot") else None
    return Response(forecast(depot))
