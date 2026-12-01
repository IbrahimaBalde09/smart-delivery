from django.db import models

from apps.logistics.models import Depot, Order, Vehicle


class OptimizationJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    name = models.CharField(max_length=120)
    delivery_date = models.DateField()
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="optimization_jobs")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    total_distance_km = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    total_duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    total_assigned_orders = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.name} - {self.delivery_date}"


class Route(models.Model):
    optimization_job = models.ForeignKey(
        OptimizationJob,
        on_delete=models.CASCADE,
        related_name="routes",
    )
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="routes")
    sequence_number = models.PositiveIntegerField(default=1)
    total_distance_km = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_duration_minutes = models.PositiveIntegerField(default=0)
    total_load_kg = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sequence_number"]

    def __str__(self) -> str:
        return f"Route {self.sequence_number} - {self.vehicle.name}"


class RouteStop(models.Model):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="route_stops")
    stop_number = models.PositiveIntegerField()
    estimated_arrival_time = models.TimeField(null=True, blank=True)
    estimated_departure_time = models.TimeField(null=True, blank=True)
    distance_from_previous_km = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        ordering = ["stop_number"]
        unique_together = ("route", "stop_number")

    def __str__(self) -> str:
        return f"{self.route} - Stop {self.stop_number}"