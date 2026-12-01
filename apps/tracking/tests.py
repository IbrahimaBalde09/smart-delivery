import base64
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.roles import DRIVER, PLANNER, set_role
from apps.logistics.models import DeliveryOutcome, Depot, Order, Vehicle
from apps.routing.models import OptimizationJob, Route, RouteStop, VehiclePosition

from . import services

MEDIA = tempfile.mkdtemp(prefix="sd-media-")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 256
SIGNATURE = "data:image/png;base64," + base64.b64encode(PNG).decode()


def user(name, role):
    u = User.objects.create_user(username=name, password="Livraison-Sure-2026")
    set_role(u, role)
    return u


@override_settings(MEDIA_ROOT=MEDIA)
class TrackingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.driver = user("karim", DRIVER)
        cls.other = user("sophie", DRIVER)
        cls.planner = user("paul", PLANNER)
        cls.depot = Depot.objects.create(name="Hub", address="1 rue", city="Lyon", postal_code="69007",
                                         latitude=Decimal("45.73"), longitude=Decimal("4.83"))
        cls.vehicle = Vehicle.objects.create(name="Fourgon", registration_number="AA-1", capacity_kg=1000,
                                             depot=cls.depot, driver=cls.driver)
        cls.today = timezone.localdate()
        cls.job = OptimizationJob.objects.create(name="j", delivery_date=cls.today, depot=cls.depot,
                                                 status=OptimizationJob.Status.SUCCESS)
        cls.route = Route.objects.create(optimization_job=cls.job, vehicle=cls.vehicle, sequence_number=1,
                                         start_time=time(8), end_time=time(12))
        cls.stops = []
        for i in range(2):
            order = Order.objects.create(
                reference=f"R{i}", customer_name=f"Client {i}", delivery_address="2 rue", delivery_city="Lyon",
                delivery_postal_code="69007", latitude=Decimal("45.74"), longitude=Decimal("4.84"), demand_kg=10,
                delivery_date=cls.today, depot=cls.depot, status=Order.Status.PLANNED,
                time_window_start=time(8), time_window_end=time(12),
            )
            cls.stops.append(RouteStop.objects.create(
                route=cls.route, order=order, stop_number=i + 1,
                estimated_arrival_time=time(9 + i), estimated_departure_time=time(9 + i, 10),
            ))

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def stop_action(self, stop, **data):
        files = {}
        if "photo" in data:
            files["photo"] = data.pop("photo")
        return self.client.post(reverse("tracking:stop_action", args=[stop.pk]), {**data, **files})

    def test_driver_full_flow_feeds_ai(self):
        self.client.force_login(self.driver)
        self.assertEqual(self.client.get(reverse("tracking:driver_route", args=[self.route.pk])).status_code, 200)
        r = self.client.post(reverse("tracking:route_action", args=[self.route.pk]), {"action": "start"})
        self.assertTrue(r.json()["ok"])
        self.assertEqual(self.stop_action(self.stops[0], action="arrive").status_code, 200)
        r = self.stop_action(self.stops[0], action="deliver", recipient="M. Dupont", signature=SIGNATURE,
                             photo=SimpleUploadedFile("colis.jpg", JPEG, content_type="image/jpeg"))
        self.assertEqual(r.json()["progress"]["delivered"], 1)

        stop = RouteStop.objects.get(pk=self.stops[0].pk)
        self.assertEqual(stop.execution_status, "delivered")
        self.assertTrue(stop.signature and stop.photo)
        self.assertEqual(stop.recipient_name, "M. Dupont")
        self.assertEqual(stop.order.status, Order.Status.DELIVERED)
        outcome = DeliveryOutcome.objects.get(order=stop.order)
        self.assertEqual(outcome.source, DeliveryOutcome.Source.FIELD)
        self.assertFalse(outcome.failed)

        # Renvoi de la même action (file hors connexion) : pas de doublon.
        self.stop_action(self.stops[0], action="deliver")
        self.assertEqual(DeliveryOutcome.objects.filter(order=stop.order).count(), 1)

    def test_failure_reschedules_order(self):
        self.client.force_login(self.driver)
        r = self.stop_action(self.stops[1], action="fail", reason="absent", note="sonnette en panne")
        self.assertEqual(r.status_code, 200)
        order = Order.objects.get(pk=self.stops[1].order_id)
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.delivery_date, services.next_working_day(self.today))
        self.assertIn("sonnette en panne", order.notes)
        self.assertTrue(DeliveryOutcome.objects.get(order=order).failed)
        self.assertEqual(self.stop_action(self.stops[0], action="fail", reason="").status_code, 400)

    def test_rejects_invalid_files(self):
        self.client.force_login(self.driver)
        r = self.stop_action(self.stops[0], action="deliver",
                             photo=SimpleUploadedFile("virus.jpg", b"MZ not an image", content_type="image/jpeg"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("photo", r.json()["error"])
        r = self.stop_action(self.stops[0], action="deliver", signature="data:text/html;base64,PHNjcmlwdD4=")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(RouteStop.objects.get(pk=self.stops[0].pk).execution_status, "pending")

    def test_only_the_assigned_driver_can_act(self):
        self.client.force_login(self.other)
        self.assertEqual(self.stop_action(self.stops[0], action="arrive").status_code, 403)
        self.assertEqual(self.client.post(reverse("tracking:route_action", args=[self.route.pk]), {"action": "start"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("tracking:driver_route", args=[self.route.pk])).status_code, 403)
        self.client.force_login(self.planner)
        self.assertEqual(self.stop_action(self.stops[0], action="arrive").status_code, 403)
        page = self.client.get(reverse("tracking:driver_route", args=[self.route.pk]))
        self.assertContains(page, "lecture seule")

    def test_positions_and_live_data(self):
        self.client.force_login(self.driver)
        url = reverse("tracking:route_action", args=[self.route.pk])
        self.assertEqual(self.client.post(url, {"action": "position", "lat": "999", "lon": "4"}).status_code, 400)
        self.client.post(url, {"action": "start"})
        self.client.post(url, {"action": "position", "lat": "45.75", "lon": "4.85", "accuracy": "12"})
        self.assertEqual(VehiclePosition.objects.filter(route=self.route).count(), 1)

        self.client.force_login(self.planner)
        self.assertEqual(self.client.get(reverse("tracking:live")).status_code, 200)
        data = self.client.get(reverse("tracking:live_data")).json()
        self.assertEqual(data["totals"]["routes"], 1)
        route = data["routes"][0]
        self.assertEqual(route["position"]["lat"], 45.75)
        self.assertEqual(route["progress"]["total"], 2)

    def test_proof_access(self):
        self.client.force_login(self.driver)
        self.stop_action(self.stops[0], action="deliver", signature=SIGNATURE)
        url = reverse("tracking:proof", args=[self.stops[0].pk, "signature"])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.planner)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_client_time_is_bounded(self):
        now = timezone.now()
        future = (now + timedelta(hours=3)).isoformat()
        old = (now - timedelta(days=3)).isoformat()
        self.assertLessEqual(services.event_time(future), timezone.now())
        self.assertGreaterEqual(services.event_time(old), now - timedelta(hours=12, seconds=5))

    def test_next_working_day_skips_sunday(self):
        saturday = date(2026, 12, 5)
        self.assertEqual(services.next_working_day(saturday), date(2026, 12, 7))

    def test_simulation_command(self):
        call_command("simulate_live_day", "--at", "10:30", stdout=open("nul" if __import__("os").name == "nt" else "/dev/null", "w"))
        self.assertTrue(RouteStop.objects.filter(route=self.route, execution_status__in=["delivered", "failed"]).exists())
        self.assertTrue(VehiclePosition.objects.filter(route=self.route).exists())
        self.assertFalse(DeliveryOutcome.objects.filter(source=DeliveryOutcome.Source.FIELD).exists())
