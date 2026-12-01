from datetime import date, time
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.logistics.models import Depot, Order, Vehicle
from apps.routing.models import OptimizationJob, Route, RouteStop

from .roles import ADMIN, DRIVER, PLANNER, role_of, set_role

STRONG = "Livraison-Sure-2026"


def make_user(username, role, **extra):
    user = User.objects.create_user(username=username, password=STRONG, **extra)
    if role:
        set_role(user, role)
    return user


class AccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("alice", ADMIN)
        cls.planner = make_user("paul", PLANNER)
        cls.driver = make_user("karim", DRIVER)
        cls.other_driver = make_user("sophie", DRIVER)
        cls.no_role = make_user("nobody", None)

        depot = Depot.objects.create(name="Hub", address="1 rue", city="Lyon", postal_code="69007",
                                     latitude=Decimal("45.73"), longitude=Decimal("4.83"))
        cls.vehicle = Vehicle.objects.create(name="Fourgon", registration_number="AA-1", capacity_kg=1000,
                                             depot=depot, driver=cls.driver)
        cls.other_vehicle = Vehicle.objects.create(name="Fourgon 2", registration_number="AA-2", capacity_kg=1000,
                                                   depot=depot, driver=cls.other_driver)
        job = OptimizationJob.objects.create(name="j", delivery_date=date.today(), depot=depot,
                                             status=OptimizationJob.Status.SUCCESS)
        order = Order.objects.create(reference="R1", customer_name="C", delivery_address="2 rue", delivery_city="Lyon",
                                     delivery_postal_code="69007", latitude=Decimal("45.74"), longitude=Decimal("4.84"),
                                     demand_kg=10, delivery_date=date.today(), depot=depot)
        cls.route = Route.objects.create(optimization_job=job, vehicle=cls.vehicle, sequence_number=1,
                                         start_time=time(8), end_time=time(12))
        RouteStop.objects.create(route=cls.route, order=order, stop_number=1,
                                 estimated_arrival_time=time(8, 30), estimated_departure_time=time(8, 40))
        cls.other_route = Route.objects.create(optimization_job=job, vehicle=cls.other_vehicle, sequence_number=2,
                                               start_time=time(8), end_time=time(12))
        cls.job = job

    def setUp(self):
        cache.clear()

    def test_roles(self):
        self.assertEqual(role_of(self.admin), ADMIN)
        self.assertEqual(role_of(self.driver), DRIVER)
        self.assertIsNone(role_of(self.no_role))
        self.assertTrue(self.admin.is_staff)
        self.assertFalse(self.planner.is_staff)

    def test_anonymous_is_sent_to_login(self):
        for url in (reverse("dashboard"), reverse("logistics:order_list"), reverse("routing:ai_center")):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertTrue(response["Location"].startswith(reverse("accounts:login")))
        self.assertEqual(self.client.get(reverse("accounts:login")).status_code, 200)

    def test_api_requires_planner_or_admin(self):
        self.assertIn(self.client.get("/api/jobs/").status_code, (401, 403))
        self.client.force_login(self.driver)
        self.assertEqual(self.client.get("/api/jobs/").status_code, 403)
        self.client.force_login(self.planner)
        self.assertEqual(self.client.get("/api/jobs/").status_code, 200)

    def test_planner_cannot_manage_users_or_fleet(self):
        self.client.force_login(self.planner)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("logistics:vehicle_list")).status_code, 200)
        for url in (reverse("accounts:user_list"), reverse("logistics:vehicle_create"), reverse("logistics:depot_create")):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(reverse("routing:ai_retrain")).status_code, 403)

    def test_admin_can_manage_users(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 200)
        response = self.client.post(reverse("accounts:user_create"), {
            "username": "nouveau", "first_name": "N", "last_name": "V", "email": "n@example.com",
            "role": DRIVER, "vehicles": [self.other_vehicle.pk], "password_mode": "manual",
            "password1": STRONG, "password2": STRONG,
        })
        self.assertRedirects(response, reverse("accounts:user_list"))
        created = User.objects.get(username="nouveau")
        self.assertEqual(role_of(created), DRIVER)
        self.other_vehicle.refresh_from_db()
        self.assertEqual(self.other_vehicle.driver, created)

    def test_weak_password_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("accounts:user_create"), {
            "username": "faible", "first_name": "F", "last_name": "A", "role": PLANNER,
            "password_mode": "manual", "password1": "12345678", "password2": "12345678",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="faible").exists())

    def test_admin_cannot_demote_self(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("accounts:user_edit", args=[self.admin.pk]), {
            "username": "alice", "first_name": "Alice", "last_name": "A", "role": PLANNER, "is_active": "on",
        })
        self.assertEqual(role_of(User.objects.get(pk=self.admin.pk)), ADMIN)

    def test_driver_sees_only_own_routes(self):
        self.client.force_login(self.driver)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("accounts:my_routes"))
        my = self.client.get(reverse("accounts:my_routes"))
        self.assertContains(my, "AA-1")
        own = reverse("routing:route_sheet", args=[self.job.pk, 1])
        other = reverse("routing:route_sheet", args=[self.job.pk, 2])
        self.assertEqual(self.client.get(own).status_code, 200)
        self.assertEqual(self.client.get(other).status_code, 403)
        for url in (reverse("logistics:order_list"), reverse("routing:optimization_job_detail", args=[self.job.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_driver_login_goes_to_my_routes_even_with_next(self):
        response = self.client.post(
            reverse("accounts:login") + "?next=/logistics/orders/",
            {"username": "karim", "password": STRONG, "next": "/logistics/orders/"},
        )
        self.assertRedirects(response, reverse("accounts:my_routes"))

    def test_login_lockout_after_repeated_failures(self):
        for _ in range(5):
            self.client.post(reverse("accounts:login"), {"username": "paul", "password": "mauvais"})
        response = self.client.post(reverse("accounts:login"), {"username": "paul", "password": STRONG})
        self.assertContains(response, "Trop de tentatives")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post(self):
        self.client.force_login(self.planner)
        self.client.post(reverse("accounts:logout"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    def test_no_open_redirect_on_vehicle_toggle(self):
        self.client.force_login(self.planner)
        response = self.client.post(reverse("logistics:vehicle_toggle", args=[self.vehicle.pk]),
                                    {"next": "https://evil.example.com/"})
        self.assertEqual(response["Location"], reverse("logistics:vehicle_list"))


class CredentialsTests(TestCase):
    """Création de chauffeurs et planificateurs par un administrateur, avec identifiants générés."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("alice", ADMIN)
        depot = Depot.objects.create(name="Hub", address="1 rue", city="Lyon", postal_code="69007")
        cls.vehicle = Vehicle.objects.create(name="Fourgon", registration_number="AB-123-CD", capacity_kg=1000, depot=depot)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin)

    def create_driver(self, first="Karim", last="Benali"):
        return self.client.post(reverse("accounts:user_create"), {
            "first_name": first, "last_name": last, "username": "", "email": "", "phone": "06 12 34 56 78",
            "role": DRIVER, "vehicles": [self.vehicle.pk], "password_mode": "generate",
        })

    def credentials(self):
        response = self.client.get(reverse("accounts:user_credentials"))
        self.assertEqual(response.status_code, 200)
        return response.context["c"]

    def test_create_driver_with_generated_credentials(self):
        response = self.create_driver()
        self.assertRedirects(response, reverse("accounts:user_credentials"), fetch_redirect_response=False)
        creds = self.credentials()
        self.assertEqual(creds["username"], "karim.benali")
        self.assertRegex(creds["password"], r"^[A-Za-z2-9]{4}-[A-Za-z2-9]{4}-[A-Za-z2-9]{4}$")
        user = User.objects.get(username="karim.benali")
        self.assertEqual(role_of(user), DRIVER)
        self.assertTrue(user.check_password(creds["password"]))
        self.assertTrue(user.profile.must_change_password)
        self.assertEqual(user.profile.phone, "06 12 34 56 78")
        self.vehicle.refresh_from_db()
        self.assertEqual(self.vehicle.driver, user)
        # La fiche ne s'affiche qu'une seule fois.
        self.assertRedirects(self.client.get(reverse("accounts:user_credentials")), reverse("accounts:user_list"))

    def test_username_is_unique(self):
        self.create_driver()
        self.client.get(reverse("accounts:user_credentials"))
        self.create_driver()
        self.assertEqual(self.credentials()["username"], "karim.benali2")

    def test_create_planner_without_vehicle(self):
        response = self.client.post(reverse("accounts:user_create"), {
            "first_name": "Paul", "last_name": "Hébert", "role": PLANNER, "password_mode": "generate",
        })
        self.assertRedirects(response, reverse("accounts:user_credentials"), fetch_redirect_response=False)
        self.assertEqual(self.credentials()["username"], "paul.hebert")

    def test_first_login_forces_password_change_then_access(self):
        self.create_driver()
        creds = self.credentials()
        self.client.logout()
        response = self.client.post(reverse("accounts:login"),
                                    {"username": creds["username"], "password": creds["password"]}, follow=True)
        self.assertEqual(response.redirect_chain[-1][0], reverse("accounts:password_change"))
        self.assertContains(response, "mot de passe provisoire")
        self.assertEqual(self.client.get("/api/jobs/").status_code, 403)
        new = "Mon-Nouveau-Secret-2026"
        self.client.post(reverse("accounts:password_change"),
                         {"old_password": creds["password"], "new_password1": new, "new_password2": new})
        self.assertFalse(User.objects.get(username=creds["username"]).profile.must_change_password)
        self.assertEqual(self.client.get(reverse("accounts:my_routes")).status_code, 200)

    def test_admin_reset_password(self):
        self.create_driver()
        old = self.credentials()["password"]
        user = User.objects.get(username="karim.benali")
        user.profile.must_change_password = False
        user.profile.save()
        response = self.client.post(reverse("accounts:user_edit", args=[user.pk]), {
            "first_name": "Karim", "last_name": "Benali", "username": "karim.benali", "role": DRIVER,
            "vehicles": [self.vehicle.pk], "is_active": "on", "reset_password": "on",
        })
        self.assertRedirects(response, reverse("accounts:user_credentials"), fetch_redirect_response=False)
        new = self.credentials()["password"]
        user.refresh_from_db()
        self.assertNotEqual(old, new)
        self.assertTrue(user.check_password(new))
        self.assertFalse(user.check_password(old))
        self.assertTrue(user.profile.must_change_password)

    def test_planner_cannot_create_accounts(self):
        planner = make_user("paul", PLANNER)
        self.client.force_login(planner)
        self.assertEqual(self.client.get(reverse("accounts:user_create") + "?role=driver").status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:user_credentials")).status_code, 403)
