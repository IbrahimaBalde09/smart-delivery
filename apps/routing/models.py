from django.db import models

from apps.logistics.models import Depot, Order, Vehicle


class OptimizationJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "En file"
        RUNNING = "running", "En cours"
        SUCCESS = "success", "Terminée"
        FAILED = "failed", "Échec"

    class Objective(models.TextChoices):
        COST = "cost", "Coût total minimal"
        DISTANCE = "distance", "Distance minimale"
        BALANCED = "balanced", "Charge équilibrée"

    name = models.CharField("nom", max_length=120)
    delivery_date = models.DateField("date de livraison")
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="optimization_jobs", verbose_name="dépôt")
    objective = models.CharField("objectif", max_length=20, choices=Objective.choices, default=Objective.COST)
    time_limit_seconds = models.PositiveIntegerField("temps de calcul max (s)", default=10)
    use_ai = models.BooleanField(
        "utiliser l'IA", default=True,
        help_text="Temps de service prédits par l'IA et prédiction des retards et échecs.",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    progress_message = models.CharField(max_length=200, blank=True)

    # Résultats agrégés
    total_distance_km = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    total_duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    total_assigned_orders = models.PositiveIntegerField(default=0)
    total_cost_eur = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    total_co2_kg = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    baseline_distance_km = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    baseline_cost_eur = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    baseline_vehicles = models.PositiveIntegerField(null=True, blank=True)
    on_time_rate = models.FloatField(null=True, blank=True)
    expected_late = models.FloatField(null=True, blank=True)
    expected_failures = models.FloatField(null=True, blank=True)
    matrix_source = models.CharField(max_length=20, blank=True)
    unassigned = models.JSONField(default=list, blank=True)
    solver_stats = models.JSONField(default=dict, blank=True)

    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "optimisation"

    def __str__(self) -> str:
        return f"{self.name} - {self.delivery_date}"

    @property
    def is_finished(self) -> bool:
        return self.status in {self.Status.SUCCESS, self.Status.FAILED}

    @property
    def runtime_seconds(self):
        if self.started_at and self.finished_at:
            return round((self.finished_at - self.started_at).total_seconds(), 1)
        return None

    @property
    def saved_distance_km(self) -> float:
        if self.baseline_distance_km is None or self.total_distance_km is None:
            return 0.0
        return max(0.0, float(self.baseline_distance_km) - float(self.total_distance_km))

    @property
    def saved_percentage(self) -> float:
        if not self.baseline_distance_km:
            return 0.0
        return round(100 * self.saved_distance_km / float(self.baseline_distance_km), 1)

    @property
    def saved_cost_eur(self) -> float:
        if self.baseline_cost_eur is None or self.total_cost_eur is None:
            return 0.0
        return max(0.0, float(self.baseline_cost_eur) - float(self.total_cost_eur))


class Route(models.Model):
    optimization_job = models.ForeignKey(OptimizationJob, on_delete=models.CASCADE, related_name="routes")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="routes")
    sequence_number = models.PositiveIntegerField(default=1)
    total_distance_km = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_duration_minutes = models.PositiveIntegerField(default=0)
    total_load_kg = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_volume_m3 = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_cost_eur = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    load_utilization = models.FloatField(default=0)
    on_time_rate = models.FloatField(null=True, blank=True)
    return_p90 = models.TimeField(null=True, blank=True)
    geometry = models.JSONField(default=list, blank=True)
    started_at = models.DateTimeField("démarrée à", null=True, blank=True)
    finished_at = models.DateTimeField("terminée à", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sequence_number"]

    def __str__(self) -> str:
        return f"Tournée {self.sequence_number} - {self.vehicle.name}"

    @property
    def execution_state(self) -> str:
        if self.finished_at:
            return "finished"
        if self.started_at:
            return "in_progress"
        return "planned"


class RouteStop(models.Model):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="route_stops")
    stop_number = models.PositiveIntegerField()
    estimated_arrival_time = models.TimeField(null=True, blank=True)
    estimated_departure_time = models.TimeField(null=True, blank=True)
    wait_minutes = models.PositiveIntegerField(default=0)
    distance_from_previous_km = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    load_after_kg = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    on_time_probability = models.FloatField(null=True, blank=True)
    arrival_p90 = models.TimeField(null=True, blank=True)
    ml_late_probability = models.FloatField(null=True, blank=True)
    ml_expected_delay = models.FloatField(null=True, blank=True)
    ml_failure_probability = models.FloatField(null=True, blank=True)
    ml_service_minutes = models.FloatField(null=True, blank=True)
    ml_reasons = models.JSONField(default=list, blank=True)

    # --- Exécution sur le terrain (saisie par le chauffeur) ---
    class Execution(models.TextChoices):
        PENDING = "pending", "À livrer"
        ARRIVED = "arrived", "Sur place"
        DELIVERED = "delivered", "Livrée"
        FAILED = "failed", "Échec"

    execution_status = models.CharField(max_length=20, choices=Execution.choices, default=Execution.PENDING)
    arrived_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=20, blank=True)
    failure_note = models.CharField(max_length=300, blank=True)
    recipient_name = models.CharField("réceptionnaire", max_length=120, blank=True)
    signature = models.FileField(upload_to="preuves/signatures/%Y/%m/", blank=True)
    photo = models.FileField(upload_to="preuves/photos/%Y/%m/", blank=True)
    event_lat = models.FloatField(null=True, blank=True)
    event_lon = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["stop_number"]
        unique_together = ("route", "stop_number")

    def __str__(self) -> str:
        return f"{self.route} - Arrêt {self.stop_number}"

    @property
    def risk_level(self) -> str:
        p = self.on_time_probability
        if p is None:
            return "unknown"
        if p >= 0.9:
            return "low"
        if p >= 0.7:
            return "medium"
        return "high"


class MLModel(models.Model):
    """Registre des modèles d'IA entraînés (métriques, date, taille d'échantillon)."""

    name = models.CharField(max_length=40, unique=True)
    title = models.CharField(max_length=120)
    version = models.PositiveIntegerField(default=1)
    trained_at = models.DateTimeField()
    train_size = models.PositiveIntegerField(default=0)
    test_size = models.PositiveIntegerField(default=0)
    metrics = models.JSONField(default=dict)
    details = models.JSONField(default=dict)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.title} v{self.version}"


class VehiclePosition(models.Model):
    """Position GPS envoyée par le téléphone du chauffeur pendant la tournée."""

    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="positions")
    latitude = models.FloatField()
    longitude = models.FloatField()
    accuracy_m = models.FloatField(null=True, blank=True)
    recorded_at = models.DateTimeField()

    class Meta:
        ordering = ["-recorded_at"]
        indexes = [models.Index(fields=["route", "-recorded_at"])]
