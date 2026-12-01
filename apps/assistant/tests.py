import json
from datetime import date
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.roles import ADMIN, DRIVER, PLANNER, set_role
from apps.logistics.models import Depot, Order

from .engine import answer, rank

STRONG = "Livraison-Sure-2026"


def make_user(name, role):
    user = User.objects.create_user(username=name, password=STRONG, first_name=name.capitalize())
    set_role(user, role)
    return user


class EngineTests(TestCase):
    def test_understands_typical_questions_with_typos(self):
        cases = [
            (PLANNER, "comment je lance une optimisation", "launch"),
            (PLANNER, "pkoi des commandes pas planifiees", "unassigned"),
            (PLANNER, "c koi le remplissage", "kpi_fill"),
            (PLANNER, "que veut dire 1 chance sur 8", "ai_chance"),
            (PLANNER, "les camions se croisent sur la carte pourquoi", "map"),
            (DRIVER, "comment lancer waze", "gps"),
            (DRIVER, "le client est pas la", "driver_absent"),
            (ADMIN, "ajouter un camion", "vehicle_add"),
        ]
        for role, question, expected in cases:
            self.assertEqual(answer(question, role).matched, expected, question)

    def test_answers_depend_on_role(self):
        self.assertEqual(rank("ajouter un camion", PLANNER)[0][0].id, "vehicle_add_planner")
        driver_ids = {e.id for e, _ in rank("créer un utilisateur", DRIVER)}
        self.assertNotIn("users_admin", driver_ids)
        self.assertNotIn("ai_update", driver_ids)

    def test_off_topic_is_not_answered_with_a_wrong_entry(self):
        for question in ("quelle recette de cuisine", "la météo de demain à paris"):
            self.assertEqual(answer(question, PLANNER).source, "inconnu", question)

    def test_greeting(self):
        self.assertIn("Bonjour", answer("bonjour", PLANNER).answer)


class AssistantViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.planner = make_user("paul", PLANNER)
        cls.driver = make_user("karim", DRIVER)
        depot = Depot.objects.create(name="Hub", address="1 rue", city="Lyon", postal_code="69007")
        Order.objects.create(reference="R1", customer_name="Boulangerie Secrète", customer_phone="0611111111",
                             delivery_address="2 rue", delivery_city="Lyon", delivery_postal_code="69007",
                             demand_kg=10, delivery_date=date.today(), depot=depot)

    def ask(self, question, page=""):
        return self.client.post(reverse("assistant:ask"), json.dumps({"question": question, "page": page}),
                                content_type="application/json").json()

    def test_login_required(self):
        response = self.client.post(reverse("assistant:ask"), "{}", content_type="application/json")
        self.assertEqual(response.status_code, 302)

    def test_planner_gets_live_figures(self):
        self.client.force_login(self.planner)
        data = self.ask("combien de commandes aujourd'hui ?")
        self.assertEqual(data["source"], "donnees")
        self.assertIn("**1** commande(s) à planifier", data["answer"])

    def test_driver_can_use_assistant_but_gets_driver_answers(self):
        self.client.force_login(self.driver)
        suggestions = self.client.get(reverse("assistant:suggestions") + "?page=accounts:my_routes").json()
        self.assertIn("Karim", suggestions["greeting"])
        data = self.ask("combien de commandes aujourd'hui ?")
        self.assertNotEqual(data["source"], "donnees")  # chiffres de l'entreprise : réservés aux planificateurs
        self.assertEqual(self.ask("où sont mes tournées")["source"], "donnees")

    @override_settings(ASSISTANT_LLM_ENABLED=False)
    def test_unknown_question_without_llm(self):
        self.client.force_login(self.planner)
        data = self.ask("quelle recette de cuisine ?")
        self.assertEqual(data["source"], "inconnu")
        self.assertTrue(data["suggestions"])

    @override_settings(ASSISTANT_LLM_ENABLED=True, ASSISTANT_LLM_MODEL="claude-opus-5-5")
    def test_llm_used_only_when_base_does_not_know_and_without_personal_data(self):
        captured = {}

        def fake_create(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(stop_reason="end_turn",
                                   content=[SimpleNamespace(type="text", text="Réponse de Claude.")])

        fake_client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=fake_create)))
        self.client.force_login(self.planner)
        with mock.patch("apps.assistant.llm.anthropic.Anthropic", return_value=fake_client) as factory:
            known = self.ask("comment lancer une optimisation")
            self.assertEqual(known["source"], "base")
            factory.assert_not_called()

            data = self.ask("Comment organiser la tournée si un client déménage ?")
            self.assertEqual(data["source"], "claude")
            self.assertEqual(data["answer"], "Réponse de Claude.")

        sent = json.dumps(captured, default=str, ensure_ascii=False)
        self.assertEqual(captured["model"], "claude-opus-5-5")
        self.assertNotIn("Boulangerie Secrète", sent)
        self.assertNotIn("0611111111", sent)
