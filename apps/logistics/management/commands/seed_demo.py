"""Génère un jeu de données de démonstration réaliste (fictif), puis entraîne l'IA.

* 3 dépôts (Lyon, Paris, Marseille) avec une flotte hétérogène ;
* ~800 clients aux habitudes de commande différentes ;
* ~7 mois d'historique : commandes, et pour chaque livraison passée le résultat
  réel (retard, échec, temps sur place) ;
* commandes à venir (seule la part déjà reçue selon l'horizon) ;
* entraînement des modèles d'IA sur cet historique.

    python manage.py seed_demo --reset
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.logistics.models import Customer, DailyWeather, Depot, Order, Vehicle
from apps.logistics.simulation import DemoSimulator
from apps.routing.models import MLModel, OptimizationJob


class Command(BaseCommand):
    help = "Génère des données de démonstration et entraîne les modèles d'IA."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Supprime d'abord toutes les données métier.")
        parser.add_argument("--seed", type=int, default=2026)
        parser.add_argument("--history-days", type=int, default=210)
        parser.add_argument("--scale", type=float, default=1.0, help="Facteur sur le nombre de clients.")
        parser.add_argument("--no-train", action="store_true", help="Ne pas entraîner les modèles d'IA.")
        parser.add_argument("--offline", action="store_true", help="Garder les adresses fictives (pas d'appel à l'API Adresse).")

    def handle(self, *args, **options):
        with transaction.atomic():
            if options["reset"]:
                OptimizationJob.objects.all().delete()
                Order.objects.all().delete()
                Customer.objects.all().delete()
                DailyWeather.objects.all().delete()
                Vehicle.objects.all().delete()
                Depot.objects.all().delete()
                MLModel.objects.all().delete()
                self.stdout.write("Données existantes supprimées.")

            DemoSimulator(
                seed=options["seed"], history_days=options["history_days"], scale=options["scale"]
            ).run(log=self.stdout.write)

        self.stdout.write(self.style.SUCCESS("Données de démonstration générées."))

        if not options["offline"]:
            from apps.logistics.management.commands.demo_real_addresses import apply_real_addresses

            self.stdout.write("Adresses réelles des points de livraison (API Adresse)…")
            apply_real_addresses(log=self.stdout.write)

        from apps.accounts.management.commands.create_demo_users import ensure_demo_users

        ensure_demo_users(log=self.stdout.write)

        if not options["no_train"]:
            from apps.routing.ai.training import train_all

            self.stdout.write("Entraînement des modèles d'IA…")
            for name, result in train_all().items():
                self.stdout.write(f"  {name:<12} {result}")
            self.stdout.write(self.style.SUCCESS("Modèles entraînés."))
