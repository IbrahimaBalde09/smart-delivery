from django.db import models


class Depot(models.Model):
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=120)
    postal_code = models.CharField(max_length=20)
    country = models.CharField(max_length=120, default="France")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Vehicle(models.Model):
    name = models.CharField(max_length=120)
    registration_number = models.CharField(max_length=50, unique=True)
    capacity_kg = models.DecimalField(max_digits=10, decimal_places=2)
    capacity_volume_m3 = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    max_stops = models.PositiveIntegerField(default=20)
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="vehicles")
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.registration_number})"


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "En attente"
        PLANNED = "planned", "Planifiée"
        DELIVERED = "delivered", "Livrée"
        CANCELLED = "cancelled", "Annulée"

    reference = models.CharField(max_length=50, unique=True)
    customer_name = models.CharField(max_length=150)
    customer_phone = models.CharField(max_length=30, blank=True)
    delivery_address = models.CharField(max_length=255)
    delivery_city = models.CharField(max_length=120)
    delivery_postal_code = models.CharField(max_length=20)
    delivery_country = models.CharField(max_length=120, default="France")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    demand_kg = models.DecimalField(max_digits=10, decimal_places=2)
    volume_m3 = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    service_time_minutes = models.PositiveIntegerField(default=10)
    delivery_date = models.DateField()
    time_window_start = models.TimeField(null=True, blank=True)
    time_window_end = models.TimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    notes = models.TextField(blank=True)
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="orders")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["delivery_date", "reference"]

    def __str__(self) -> str:
        return self.reference