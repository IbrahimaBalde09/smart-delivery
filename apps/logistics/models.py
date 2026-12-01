from datetime import time

from django.core.exceptions import ValidationError
from django.db import models


class Depot(models.Model):
    name = models.CharField("nom", max_length=120)
    address = models.CharField("adresse", max_length=255)
    city = models.CharField("ville", max_length=120)
    postal_code = models.CharField("code postal", max_length=20)
    country = models.CharField("pays", max_length=120, default="France")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    opening_time = models.TimeField("ouverture", default=time(7, 0))
    closing_time = models.TimeField("fermeture", default=time(20, 0))
    is_active = models.BooleanField("actif", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "dépôt"

    def __str__(self) -> str:
        return self.name

    @property
    def is_geocoded(self) -> bool:
        return self.latitude is not None and self.longitude is not None


class Vehicle(models.Model):
    class Kind(models.TextChoices):
        VAN = "van", "Fourgon"
        TRUCK = "truck", "Porteur"
        EV = "ev", "Utilitaire électrique"
        BIKE = "bike", "Vélo cargo"

    name = models.CharField("nom", max_length=120)
    registration_number = models.CharField("immatriculation", max_length=50, unique=True)
    kind = models.CharField("type", max_length=10, choices=Kind.choices, default=Kind.VAN)
    capacity_kg = models.DecimalField("capacité (kg)", max_digits=10, decimal_places=2)
    capacity_volume_m3 = models.DecimalField("volume (m³)", max_digits=10, decimal_places=2, default=0)
    max_stops = models.PositiveIntegerField("arrêts max", default=25)
    shift_start = models.TimeField("début de service", default=time(8, 0))
    shift_end = models.TimeField("fin de service", default=time(18, 0))
    cost_per_km = models.DecimalField("coût / km (€)", max_digits=6, decimal_places=2, default=0.45)
    fixed_cost = models.DecimalField("coût fixe / jour (€)", max_digits=8, decimal_places=2, default=60)
    co2_g_per_km = models.PositiveIntegerField("CO₂ (g/km)", default=210)
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="vehicles", verbose_name="dépôt")
    is_available = models.BooleanField("disponible", default=True)
    driver = models.ForeignKey(
        "auth.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="vehicles",
        verbose_name="chauffeur", help_text="Le chauffeur voit les tournées de ce véhicule.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["depot__name", "name"]
        verbose_name = "véhicule"

    def __str__(self) -> str:
        return f"{self.name} ({self.registration_number})"

    def clean(self):
        if self.shift_start and self.shift_end and self.shift_end <= self.shift_start:
            raise ValidationError({"shift_end": "La fin de service doit suivre le début."})


class Customer(models.Model):
    """Client récurrent : sert à apprendre ses habitudes (commandes, absences, retards)."""

    code = models.CharField("code", max_length=30, unique=True)
    name = models.CharField("nom", max_length=150)
    segment = models.CharField("activité", max_length=60, blank=True)
    phone = models.CharField("téléphone", max_length=30, blank=True)
    address = models.CharField("adresse", max_length=255)
    postal_code = models.CharField("code postal", max_length=20)
    city = models.CharField("ville", max_length=120)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="customers", verbose_name="dépôt")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "client"

    def __str__(self) -> str:
        return self.name


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "À planifier"
        PLANNED = "planned", "Planifiée"
        DELIVERED = "delivered", "Livrée"
        CANCELLED = "cancelled", "Annulée"

    class Priority(models.IntegerChoices):
        NORMAL = 1, "Normale"
        HIGH = 2, "Haute"
        CRITICAL = 3, "Critique"

    reference = models.CharField("référence", max_length=50, unique=True)
    customer_name = models.CharField("client", max_length=150)
    customer_phone = models.CharField("téléphone", max_length=30, blank=True)
    delivery_address = models.CharField("adresse", max_length=255)
    delivery_city = models.CharField("ville", max_length=120)
    delivery_postal_code = models.CharField("code postal", max_length=20)
    delivery_country = models.CharField("pays", max_length=120, default="France")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    demand_kg = models.DecimalField("poids (kg)", max_digits=10, decimal_places=2)
    volume_m3 = models.DecimalField("volume (m³)", max_digits=10, decimal_places=2, default=0)
    service_time_minutes = models.PositiveIntegerField("temps de service (min)", default=10)
    delivery_date = models.DateField("date de livraison", db_index=True)
    time_window_start = models.TimeField("créneau début", null=True, blank=True)
    time_window_end = models.TimeField("créneau fin", null=True, blank=True)
    priority = models.PositiveSmallIntegerField("priorité", choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField("statut", max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    notes = models.TextField("notes", blank=True)
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="orders", verbose_name="dépôt")
    customer = models.ForeignKey(
        Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders", verbose_name="client"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["delivery_date", "reference"]
        verbose_name = "commande"
        indexes = [models.Index(fields=["depot", "delivery_date", "status"])]

    def __str__(self) -> str:
        return self.reference

    def clean(self):
        if self.time_window_start and self.time_window_end and self.time_window_end <= self.time_window_start:
            raise ValidationError({"time_window_end": "La fin du créneau doit suivre le début."})

    @property
    def is_geocoded(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    @property
    def time_window_label(self) -> str:
        if not self.time_window_start and not self.time_window_end:
            return "Journée"
        start = self.time_window_start.strftime("%H:%M") if self.time_window_start else "—"
        end = self.time_window_end.strftime("%H:%M") if self.time_window_end else "—"
        return f"{start} – {end}"


class DeliveryOutcome(models.Model):
    """Ce qui s'est réellement passé lors d'une livraison (données d'apprentissage de l'IA)."""

    class FailureReason(models.TextChoices):
        NONE = "", "—"
        ABSENT = "absent", "Client absent"
        CLOSED = "closed", "Établissement fermé"
        REFUSED = "refused", "Livraison refusée"
        ACCESS = "access", "Accès impossible"

    class Source(models.TextChoices):
        SIMULATION = "simulation", "Simulation (démo)"
        FIELD = "terrain", "Terrain (chauffeur)"

    # Plusieurs résultats possibles par commande : un nouvel essai après un échec.
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="outcomes")
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.SIMULATION)
    planned_arrival = models.TimeField("arrivée prévue")
    actual_arrival = models.TimeField("arrivée réelle")
    delay_minutes = models.IntegerField("retard (min)")
    is_late = models.BooleanField("en retard", default=False)
    failed = models.BooleanField("échec", default=False)
    failure_reason = models.CharField(max_length=20, choices=FailureReason.choices, blank=True)
    actual_service_minutes = models.FloatField("temps sur place réel (min)")
    stop_rank = models.PositiveIntegerField("rang dans la tournée")
    route_stops = models.PositiveIntegerField("arrêts de la tournée")
    leg_km = models.FloatField("distance depuis l'arrêt précédent (km)")
    vehicle_kind = models.CharField(max_length=10, choices=Vehicle.Kind.choices)
    rain_mm = models.FloatField("pluie (mm)", default=0)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "résultat de livraison"


class DailyWeather(models.Model):
    """Pluie journalière par dépôt (historique ou prévision Open-Meteo)."""

    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="weather")
    date = models.DateField()
    rain_mm = models.FloatField(default=0)
    source = models.CharField(max_length=20, default="simulation")

    class Meta:
        unique_together = ("depot", "date")
        ordering = ["date"]
