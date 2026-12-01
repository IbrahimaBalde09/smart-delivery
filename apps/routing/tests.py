import math
import random
import tempfile
from datetime import date, time, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.logistics.models import Depot, Order, Vehicle

from . import solver
from .ai.forecasting import forecast
from .ai.risk import LegInput, simulate_route
from .geo import estimated_matrix, haversine_km
from .models import OptimizationJob

class PlannerClientMixin:
    """Connecte un planificateur avant chaque test (toutes les pages exigent une connexion)."""

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import User

        from apps.accounts.roles import PLANNER, set_role

        user, _ = User.objects.get_or_create(username="planner.test")
        set_role(user, PLANNER)
        self.client.force_login(user)


ROUTING_TEST = {
    "USE_OSRM": False,
    "OSRM_URL": "http://invalid",
    "OSRM_TIMEOUT": 1,
    "DETOUR_FACTOR": 1.35,
    "FALLBACK_SPEED_KMH": 28,
    "CO2_KG_PER_KM": 0.21,
    "DRIVER_COST_EUR_PER_HOUR": 24,
    "DEFAULT_TIME_LIMIT_S": 2,
    "MONTE_CARLO_RUNS": 100,
}


def make_problem(n=20, vehicles=3, capacity=500, seed=1, windows=False, **kwargs):
    rng = random.Random(seed)
    depot = (45.75, 4.85)
    stops = []
    for i in range(n):
        tw = (None, None)
        if windows and i % 3 == 0:
            tw = (8 * 3600, 12 * 3600)
        elif windows and i % 3 == 1:
            tw = (13 * 3600, 17 * 3600)
        stops.append(
            solver.StopInput(
                id=i + 1,
                lat=depot[0] + rng.uniform(-0.04, 0.04),
                lon=depot[1] + rng.uniform(-0.05, 0.05),
                demand_kg=rng.uniform(10, 80),
                volume_m3=rng.uniform(0.1, 0.6),
                service_s=600,
                tw_start_s=tw[0],
                tw_end_s=tw[1],
            )
        )
    matrix = None
    with override_settings(ROUTING=ROUTING_TEST):
        matrix = estimated_matrix([depot] + [(s.lat, s.lon) for s in stops])
    fleet = [
        solver.VehicleInput(id=100 + v, capacity_kg=capacity, capacity_m3=8, max_stops=15)
        for v in range(vehicles)
    ]
    return solver.Problem(
        depot_lat=depot[0], depot_lon=depot[1], stops=stops, vehicles=fleet,
        distance_m=matrix.distance_m, duration_s=matrix.duration_s, time_limit_s=2, **kwargs,
    )


class GeoTests(TestCase):
    def test_haversine_paris_lyon(self):
        self.assertAlmostEqual(haversine_km(48.8566, 2.3522, 45.7640, 4.8357), 392, delta=5)

    @override_settings(ROUTING=ROUTING_TEST)
    def test_estimated_matrix_symmetric_with_zero_diagonal(self):
        m = estimated_matrix([(45.75, 4.85), (45.76, 4.86), (45.70, 4.80)])
        for i in range(3):
            self.assertEqual(m.distance_m[i][i], 0)
            for j in range(3):
                self.assertEqual(m.distance_m[i][j], m.distance_m[j][i])
        self.assertEqual(m.source, "estimation")


class SolverTests(TestCase):
    def assert_feasible(self, problem, solution):
        stops = {s.id: s for s in problem.stops}
        vehicles = {v.id: v for v in problem.vehicles}
        seen = []
        for route in solution.routes:
            vehicle = vehicles[route.vehicle_id]
            self.assertLessEqual(route.load_kg, vehicle.capacity_kg + 1e-6)
            self.assertLessEqual(len(route.stops), vehicle.max_stops)
            self.assertGreaterEqual(route.start_s, vehicle.shift_start_s)
            self.assertLessEqual(route.end_s, vehicle.shift_end_s)
            for planned in route.stops:
                stop = stops[planned.stop_id]
                if stop.tw_start_s is not None:
                    self.assertGreaterEqual(planned.arrival_s, stop.tw_start_s)
                if stop.tw_end_s is not None:
                    self.assertLessEqual(planned.arrival_s, stop.tw_end_s)
                seen.append(planned.stop_id)
        self.assertEqual(len(seen), len(set(seen)), "un arrêt est servi deux fois")
        self.assertEqual(set(seen) | set(solution.dropped), set(stops))

    def test_all_orders_served_and_constraints_respected(self):
        problem = make_problem(n=25, vehicles=3, capacity=600)
        solution = solver.solve(problem)
        self.assertEqual(solution.stats["status"], "ok")
        self.assertEqual(solution.dropped, [])
        self.assert_feasible(problem, solution)

    def test_time_windows_respected(self):
        problem = make_problem(n=24, vehicles=4, capacity=800, windows=True)
        solution = solver.solve(problem)
        self.assertEqual(solution.dropped, [])
        self.assert_feasible(problem, solution)

    def test_capacity_forces_several_vehicles(self):
        problem = make_problem(n=20, vehicles=5, capacity=300)
        total = sum(s.demand_kg for s in problem.stops)
        solution = solver.solve(problem)
        self.assertGreaterEqual(len(solution.routes), math.ceil(total / 300))
        self.assert_feasible(problem, solution)

    def test_oversized_order_is_dropped_not_failing(self):
        problem = make_problem(n=10, vehicles=2, capacity=500)
        problem.stops[0].demand_kg = 5000
        solution = solver.solve(problem)
        self.assertEqual(solution.dropped, [problem.stops[0].id])
        self.assert_feasible(problem, solution)

    def test_optimizer_beats_nearest_neighbour_baseline(self):
        problem = make_problem(n=30, vehicles=4, capacity=700, windows=True, objective="distance")
        solution = solver.solve(problem)
        baseline = solver.nearest_neighbour_baseline(problem, {s.stop_id for r in solution.routes for s in r.stops})
        self.assertLessEqual(solution.distance_m, baseline.distance_m)

    def test_baseline_respects_time_windows(self):
        problem = make_problem(n=24, vehicles=4, capacity=800, windows=True)
        baseline = solver.nearest_neighbour_baseline(problem)
        self.assert_feasible(problem, baseline)


class RiskTests(TestCase):
    def test_tight_window_is_riskier_than_loose_window(self):
        legs_tight = [LegInput(travel_s=1800, service_s=600, tw_start_s=None, tw_end_s=8 * 3600 + 1850)]
        legs_loose = [LegInput(travel_s=1800, service_s=600, tw_start_s=None, tw_end_s=12 * 3600)]
        tight = simulate_route(8 * 3600, legs_tight, 1800, runs=500)
        loose = simulate_route(8 * 3600, legs_loose, 1800, runs=500)
        self.assertLess(tight.on_time_probability[0], 0.8)
        self.assertGreater(loose.on_time_probability[0], 0.99)
        self.assertGreaterEqual(tight.return_p90_s, tight.return_p50_s)


EMPTY_MODELS_DIR = tempfile.mkdtemp(prefix="sd-models-empty-")


@override_settings(ROUTING=ROUTING_TEST, ROUTING_RUN_SYNC=True, ML_MODELS_DIR=EMPTY_MODELS_DIR, WEATHER_ENABLED=False)
class EndToEndTests(PlannerClientMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.depot = Depot.objects.create(
            name="Hub Test", address="1 rue", city="Lyon", postal_code="69007",
            latitude=Decimal("45.733"), longitude=Decimal("4.834"),
        )
        for i in range(3):
            Vehicle.objects.create(
                name=f"Fourgon {i}", registration_number=f"T-{i}", capacity_kg=Decimal("800"),
                capacity_volume_m3=Decimal("12"), depot=cls.depot,
            )
        rng = random.Random(3)
        cls.today = date.today()
        for i in range(18):
            Order.objects.create(
                reference=f"T-{i:03d}", customer_name=f"Client {i}", delivery_address="x", delivery_city="Lyon",
                delivery_postal_code="69000",
                latitude=Decimal(f"{45.75 + rng.uniform(-0.03, 0.03):.6f}"),
                longitude=Decimal(f"{4.85 + rng.uniform(-0.04, 0.04):.6f}"),
                demand_kg=Decimal(f"{rng.uniform(20, 90):.1f}"), delivery_date=cls.today, depot=cls.depot,
                time_window_start=time(8, 0) if i % 2 else None, time_window_end=time(13, 0) if i % 2 else None,
            )

    def test_launch_from_form_runs_and_persists_routes(self):
        response = self.client.post(
            reverse("routing:optimization_job_create"),
            {"depot": self.depot.pk, "delivery_date": self.today.isoformat(), "objective": "cost", "time_limit_seconds": 2},
        )
        job = OptimizationJob.objects.get()
        self.assertRedirects(response, reverse("routing:optimization_job_detail", args=[job.pk]))
        self.assertEqual(job.status, OptimizationJob.Status.SUCCESS, job.error_message)
        self.assertEqual(job.total_assigned_orders, 18)
        self.assertEqual(job.matrix_source, "estimation")
        self.assertIsNotNone(job.baseline_distance_km)
        self.assertGreater(job.on_time_rate, 0)
        self.assertEqual(Order.objects.filter(status=Order.Status.PLANNED).count(), 18)

        for name in ("optimization_job_detail", "optimization_job_risk", "optimization_job_export_csv", "optimization_job_status"):
            self.assertEqual(self.client.get(reverse(f"routing:{name}", args=[job.pk])).status_code, 200, name)
        sheet = self.client.get(reverse("routing:route_sheet", args=[job.pk, 1]))
        self.assertContains(sheet, "FEUILLE DE ROUTE")

        # Relancer remet les commandes à planifier puis replanifie
        self.client.post(reverse("routing:optimization_job_rerun", args=[job.pk]))
        rerun = OptimizationJob.objects.latest("created_at")
        self.assertEqual(rerun.status, OptimizationJob.Status.SUCCESS)
        self.assertEqual(rerun.total_assigned_orders, 18)

    def test_job_without_orders_fails_cleanly(self):
        job = OptimizationJob.objects.create(name="vide", delivery_date=self.today + timedelta(days=30), depot=self.depot)
        from .services import run_optimization_job

        run_optimization_job(job)
        self.assertEqual(job.status, OptimizationJob.Status.FAILED)
        self.assertIn("Aucune commande", job.error_message)

    def test_pages_render(self):
        for url in (
            reverse("dashboard"),
            reverse("routing:optimization_job_list"),
            reverse("routing:optimization_job_create"),
            reverse("routing:multi_depot_optimization"),
            reverse("routing:demand_prediction"),
            reverse("logistics:order_list") + "?q=T-00&status=pending",
            reverse("logistics:vehicle_list"),
            reverse("logistics:depot_list"),
            reverse("logistics:order_import"),
            reverse("logistics:order_create"),
        ):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_api_creates_job(self):
        response = self.client.post(
            "/api/jobs/",
            {"depot": self.depot.pk, "delivery_date": self.today.isoformat(), "objective": "distance", "time_limit_seconds": 2},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 202, response.content)
        detail = self.client.get(f"/api/jobs/{response.json()['id']}/").json()
        self.assertEqual(detail["status"], "success")
        self.assertTrue(detail["routes"])


class ForecastTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        depot = Depot.objects.create(name="D", address="a", city="c", postal_code="1", latitude=1, longitude=1)
        Vehicle.objects.create(name="V", registration_number="V1", capacity_kg=1000, depot=depot)
        rng = random.Random(0)
        orders = []
        today = date.today()
        weekday = [30, 32, 34, 32, 40, 15, 0]
        for offset in range(-200, 0):
            day = today + timedelta(days=offset)
            mean = weekday[day.weekday()]
            for i in range(max(0, int(rng.gauss(mean, 3))) if mean else 0):
                orders.append(Order(
                    reference=f"F{offset}-{i}", customer_name="c", delivery_address="a", delivery_city="c",
                    delivery_postal_code="1", demand_kg=50, delivery_date=day, depot=depot,
                    status=Order.Status.DELIVERED,
                ))
        Order.objects.bulk_create(orders)

    def test_forecast_learns_weekly_pattern(self):
        result = forecast(None)
        self.assertTrue(result["ready"])
        self.assertEqual(len(result["forecast"]), 14)
        self.assertEqual(result["closed_days"], ["dim."])
        by_weekday = {date.fromisoformat(f["date"]).weekday(): f for f in result["forecast"][:7]}
        self.assertEqual(by_weekday[6]["p50"], 0)
        self.assertGreater(by_weekday[4]["p50"], by_weekday[5]["p50"] * 1.8)  # vendredi ≫ samedi
        for f in result["forecast"]:
            self.assertLessEqual(f["p10"], f["p50"])
            self.assertLessEqual(f["p50"], f["p90"])
        self.assertLess(result["backtest"]["mape"], 20)

    def test_not_ready_without_history(self):
        Order.objects.all().delete()
        self.assertFalse(forecast(None)["ready"])


AI_MODELS_DIR = tempfile.mkdtemp(prefix="sd-models-")


@override_settings(ROUTING=ROUTING_TEST, ROUTING_RUN_SYNC=True, ML_MODELS_DIR=AI_MODELS_DIR, WEATHER_ENABLED=False)
class AITests(PlannerClientMixin, TestCase):
    """Entraîne les modèles sur un petit historique simulé puis vérifie leur usage de bout en bout."""

    @classmethod
    def setUpTestData(cls):
        from apps.logistics.simulation import DemoSimulator

        from .ai.training import train_all

        DemoSimulator(seed=11, history_days=160, scale=0.2).run(log=lambda *_: None)
        cls.training = train_all()

    def test_models_are_trained_and_beat_baselines(self):
        from .models import MLModel

        models = {m.name: m for m in MLModel.objects.all()}
        self.assertEqual(set(models), {"late", "delay", "failure", "service", "propensity"})
        self.assertGreater(models["late"].metrics["auc"], 0.7)
        # Échantillon réduit (peu d'échecs) : on vérifie seulement « mieux que le hasard ».
        self.assertGreater(models["failure"].metrics["auc"], 0.5)
        self.assertGreater(models["propensity"].metrics["auc"], 0.75)
        self.assertLess(models["service"].metrics["mae"], models["service"].metrics["mae_baseline"])
        self.assertLess(models["delay"].metrics["mae"], models["delay"].metrics["mae_baseline"])

    def test_no_customer_history_leak(self):
        from .ai.stop_models import history_frame

        df = history_frame()
        first = df.sort_values("date").groupby("customer_id").head(1)
        self.assertTrue((first["cust_n"] == 0).all(), "la 1re livraison d'un client ne doit pas connaître son historique")

    def test_optimization_uses_ai_predictions(self):
        depot = Depot.objects.get(name__contains="Lyon")
        job = OptimizationJob.objects.create(name="ia", delivery_date=date.today(), depot=depot, time_limit_seconds=2)
        from .services import run_optimization_job

        run_optimization_job(job)
        self.assertEqual(job.status, OptimizationJob.Status.SUCCESS, job.error_message)
        self.assertTrue(job.solver_stats["ai_service_times"])
        self.assertIsNotNone(job.expected_failures)
        stops = list(job.routes.first().stops.all())
        for stop in stops:
            self.assertTrue(0 <= stop.ml_failure_probability <= 1)
            self.assertTrue(0 <= stop.ml_late_probability <= 1)
            self.assertGreater(stop.ml_service_minutes, 0)
            self.assertIsInstance(stop.ml_reasons, list)
        response = self.client.get(reverse("routing:optimization_job_detail", args=[job.pk]))
        self.assertContains(response, "Avis de l")
        self.assertEqual(self.client.get(reverse("routing:optimization_job_risk", args=[job.pk])).status_code, 200)

    def test_anticipation_and_pages(self):
        from .ai.anticipation import anticipation

        depot = Depot.objects.get(name__contains="Paris")
        result = anticipation(depot, date.today() + timedelta(days=3))
        self.assertGreaterEqual(result["expected_total"], result["booked"])
        self.assertGreater(result["expected_extra"], 0)
        for row in result["customers"]:
            self.assertTrue(0.15 <= row["probability"] <= 1)
        for url in (reverse("routing:ai_center"), reverse("routing:anticipation") + f"?depot={depot.pk}", reverse("dashboard")):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        api = self.client.get(f"/api/ai/anticipation/?depot={depot.pk}").json()
        self.assertIn("expected_total", api)
        self.assertEqual(len(self.client.get("/api/ai/models/").json()), 5)


class PlainLanguageTests(PlannerClientMixin, TestCase):
    def test_filters_speak_plainly(self):
        from .templatetags.ui import chance, likelihood, risk_label

        self.assertEqual(chance(0.125), "environ 1 chance sur 8")
        self.assertEqual(chance(0.7), "environ 7 chances sur 10")
        self.assertEqual(risk_label(0.30, "failure"), "Élevé")
        self.assertEqual(risk_label(0.12, "failure"), "À surveiller")
        self.assertEqual(risk_label(0.03, "late"), "Faible")
        self.assertEqual(likelihood(0.85), "Très probable")

    def test_verdict_sentences(self):
        from .ai.plain import verdict

        v = verdict("late", {"auc": 0.88, "top10_capture": 0.44})
        self.assertEqual(v["stars"], 5)
        self.assertIn("44 %", v["sentence"])
        v = verdict("service", {"mae": 2.5, "mae_baseline": 4.1, "improvement_pct": 39})
        self.assertIn("2,5 minutes", v["sentence"])

    def test_guide_and_center_render_without_models(self):
        self.assertContains(self.client.get(reverse("routing:ai_guide")), "Comprendre l")
        with override_settings(ML_MODELS_DIR=EMPTY_MODELS_DIR):
            self.assertContains(self.client.get(reverse("routing:ai_center")), "Pas encore prête")


class NavigationTests(TestCase):
    def test_french_instructions(self):
        from .navigation import instruction

        self.assertEqual(instruction({"maneuver": {"type": "turn", "modifier": "left"}, "name": "Quai d'Ivry"}),
                         "Tourner à gauche sur Quai d'Ivry")
        self.assertEqual(instruction({"maneuver": {"type": "roundabout", "exit": 2}, "name": "Rue X"}),
                         "Au rond-point, prendre la 2ᵉ sortie sur Rue X")
        self.assertEqual(instruction({"maneuver": {"type": "depart"}, "name": ""}), "Partir")
        self.assertEqual(instruction({"maneuver": {"type": "end of road", "modifier": "right"}, "name": "Rue Y"}),
                         "Au bout de la route, tourner à droite sur Rue Y")

    def test_google_maps_segments_cover_whole_route(self):
        from .navigation import google_maps_segments

        points = [(45.0 + i / 100, 4.8) for i in range(15)]
        segments = google_maps_segments(points)
        self.assertEqual(segments[0]["from"], 0)
        self.assertEqual(segments[-1]["to"], 14)
        for a, b in zip(segments, segments[1:]):
            self.assertEqual(a["to"], b["from"])

    def test_pretty_street(self):
        from apps.logistics.geocoding import pretty_street

        self.assertEqual(pretty_street("Rue de bir-hakeim"), "Rue de Bir-Hakeim")
        self.assertEqual(pretty_street("Rue mission de france"), "Rue Mission de France")
        self.assertEqual(pretty_street("Quai d'ivry"), "Quai d'Ivry")
