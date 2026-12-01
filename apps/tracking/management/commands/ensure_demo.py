"""Prépare une instance en ligne au démarrage (Render) : idempotent, peut tourner à chaque redémarrage.

1. crée le compte administrateur à partir de DJANGO_ADMIN_USERNAME / DJANGO_ADMIN_PASSWORD ;
2. génère les données de démonstration si la base est vide ou si elles sont périmées
   (plus aucune commande à venir : la démo « vieillit » d'un jour chaque jour) ;
3. applique DEMO_PASSWORD aux comptes de démo (consultable dans le tableau de bord Render) ;
4. entraîne l'IA si les modèles manquent (disque éphémère : ils disparaissent au redémarrage) ;
5. optimise les tournées du jour et simule leur avancement, pour une démo jamais vide.

    python manage.py ensure_demo
"""

import os
import time

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.logistics.models import Depot, Order, Vehicle
from apps.routing.ai import registry
from apps.routing.models import OptimizationJob


class Command(BaseCommand):
    help = "Prépare l'instance de démonstration (compte admin, données, IA, tournées du jour)."

    def log(self, message):
        self.stdout.write(f"[ensure_demo] {message}")
        self.stdout.flush()

    def handle(self, *args, **options):
        started = time.perf_counter()
        today = timezone.localdate()

        # 1. Administrateur
        username = os.getenv("DJANGO_ADMIN_USERNAME", "admin")
        password = os.getenv("DJANGO_ADMIN_PASSWORD")
        if password and not User.objects.filter(username=username).exists():
            User.objects.create_superuser(username=username, email="", password=password)
            self.log(f"compte administrateur « {username} » créé")

        # 2. Données de démonstration
        stale = not Order.objects.filter(delivery_date__gte=today).exists()
        reseeded = False
        if not Depot.objects.exists() or stale:
            self.log("génération des données de démonstration…")
            call_command(
                "seed_demo", reset=True, no_train=True,
                scale=float(os.getenv("DEMO_SCALE", "1")),
                offline=os.getenv("DEMO_OFFLINE", "false").lower() in ("1", "true", "yes"),
            )
            reseeded = True

        # 3. Comptes de démonstration
        from apps.accounts.management.commands.create_demo_users import ensure_demo_users

        ensure_demo_users(fixed_password=os.getenv("DEMO_PASSWORD") or None, log=self.log)

        # 4. IA
        if reseeded or not registry.is_ready("late", "delay", "failure", "service", "propensity"):
            self.log("entraînement des modèles d'IA…")
            from apps.routing.ai.training import train_all

            for name, result in train_all().items():
                self.log(f"  {name}: {result}")

        # 5. Tournées du jour + avancement simulé
        if os.getenv("DEMO_AUTO_OPTIMIZE", "true").lower() in ("1", "true", "yes"):
            from apps.routing.services import run_optimization_job

            for depot in Depot.objects.filter(is_active=True):
                has_pending = Order.objects.filter(depot=depot, delivery_date=today, status=Order.Status.PENDING).exists()
                done = OptimizationJob.objects.filter(depot=depot, delivery_date=today,
                                                      status=OptimizationJob.Status.SUCCESS).exists()
                if has_pending and not done and Vehicle.objects.filter(depot=depot, is_available=True).exists():
                    job = OptimizationJob.objects.create(
                        name=f"{depot.city} · {today:%d/%m/%Y} · démo", delivery_date=today, depot=depot,
                        time_limit_seconds=int(os.getenv("DEMO_TIME_LIMIT", "5")),
                    )
                    run_optimization_job(job)
                    self.log(f"optimisation {depot.city} : {job.get_status_display()} {job.error_message}")
            call_command("simulate_live_day")

        self.log(f"instance prête en {time.perf_counter() - started:.0f} s")
