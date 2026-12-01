"""Simule l'avancement des tournées du jour jusqu'à maintenant (démonstration du suivi en direct).

Pour chaque tournée optimisée aujourd'hui (dernier plan de chaque dépôt) :
* les arrêts dont l'heure prévue est passée sont livrés, ou en échec selon le
  risque prédit par l'IA, avec un retard aléatoire réaliste ;
* une position GPS est placée entre le dernier arrêt fait et le suivant.

Les résultats sont marqués « simulation » : ils ne se mélangent pas aux
livraisons réelles des chauffeurs dans les statistiques.

    python manage.py simulate_live_day [--at 14:30] [--reset]
"""

import random
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.logistics.models import DeliveryOutcome, Order
from apps.routing.models import RouteStop, VehiclePosition
from apps.tracking import services
from apps.tracking.views import _latest_routes


class Command(BaseCommand):
    help = "Fait avancer les tournées du jour jusqu'à l'heure indiquée (démo du suivi en direct)."

    def add_arguments(self, parser):
        parser.add_argument("--at", help="Heure simulée (HH:MM). Par défaut : maintenant.")
        parser.add_argument("--reset", action="store_true", help="Remet d'abord les tournées du jour à zéro.")
        parser.add_argument("--seed", type=int, default=7)

    def handle(self, *args, **options):
        rng = random.Random(options["seed"])
        today = timezone.localdate()
        now = timezone.now()
        if options["at"]:
            h, m = map(int, options["at"].split(":"))
            now = timezone.make_aware(datetime.combine(today, time(h, m)))

        routes = list(_latest_routes(today))
        if not routes:
            self.stdout.write(self.style.WARNING("Aucune tournée optimisée aujourd'hui : lancez d'abord une optimisation."))
            return

        if options["reset"]:
            for route in routes:
                RouteStop.objects.filter(route=route).update(
                    execution_status="pending", arrived_at=None, completed_at=None, failure_reason="", failure_note="")
                VehiclePosition.objects.filter(route=route).delete()
                route.started_at = route.finished_at = None
                route.save(update_fields=["started_at", "finished_at"])

        done = failed = 0
        for route in routes:
            stops = list(route.stops.select_related("order").order_by("stop_number"))
            start = services.planned_datetime(route, route.start_time)
            if not start or start > now:
                continue
            route.started_at = route.started_at or start + timedelta(minutes=rng.randint(-5, 10))
            route.save(update_fields=["started_at"])
            drift = 0.0
            last_pos = (float(route.optimization_job.depot.latitude), float(route.optimization_job.depot.longitude))
            next_pos = None
            for stop in stops:
                if stop.execution_status != "pending":
                    last_pos = (float(stop.order.latitude), float(stop.order.longitude))
                    continue
                planned = services.planned_datetime(route, stop.estimated_arrival_time)
                drift += rng.gauss(1.0, 3.0)
                arrived = planned + timedelta(minutes=max(-5.0, drift))
                if arrived > now:
                    next_pos = (float(stop.order.latitude), float(stop.order.longitude))
                    break
                service = (stop.ml_service_minutes or stop.order.service_time_minutes) * rng.uniform(0.8, 1.3)
                stop.arrived_at = arrived
                stop.completed_at = min(now, arrived + timedelta(minutes=service))
                if rng.random() < (stop.ml_failure_probability or 0.06):
                    stop.execution_status = RouteStop.Execution.FAILED
                    stop.failure_reason = rng.choice(["absent", "absent", "closed", "refused"])
                    failed += 1
                else:
                    stop.execution_status = RouteStop.Execution.DELIVERED
                    Order.objects.filter(pk=stop.order_id).update(status=Order.Status.DELIVERED)
                    done += 1
                stop.save()
                services.record_outcome(stop, failed=stop.execution_status == "failed",
                                        source=DeliveryOutcome.Source.SIMULATION)
                last_pos = (float(stop.order.latitude), float(stop.order.longitude))
            if next_pos is None and all(s.execution_status != "pending" for s in route.stops.all()):
                route.finished_at = route.finished_at or min(now, services.planned_datetime(route, route.end_time))
                route.save(update_fields=["finished_at"])
                next_pos = last_pos
            target = next_pos or last_pos
            share = rng.uniform(0.3, 0.8)
            VehiclePosition.objects.create(
                route=route,
                latitude=last_pos[0] + (target[0] - last_pos[0]) * share,
                longitude=last_pos[1] + (target[1] - last_pos[1]) * share,
                accuracy_m=rng.uniform(5, 25),
                recorded_at=now - timedelta(minutes=rng.randint(0, 3)),
            )
        self.stdout.write(self.style.SUCCESS(
            f"{len(routes)} tournée(s) avancée(s) jusqu'à {timezone.localtime(now):%H:%M} : {done} livraison(s), {failed} échec(s)."
        ))
