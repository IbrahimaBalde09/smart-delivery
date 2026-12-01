"""Remplace les adresses fictives des clients de démo par l'adresse réelle de leur point GPS.

Le simulateur place chaque client à une position GPS aléatoire dans son quartier
et lui invente une adresse. Cette commande retrouve l'adresse réelle la plus
proche (géocodage inverse, API Adresse) pour que l'adresse imprimée sur la
feuille de route corresponde exactement au point de livraison du guidage.

    python manage.py demo_real_addresses
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.logistics.geocoding import reverse_geocode_batch
from apps.logistics.models import Customer, Order

MAX_DISTANCE_M = 250  # au-delà (parc, voie ferrée…), on garde l'adresse existante
CHUNK = 1000


def apply_real_addresses(log=print) -> int:
    customers = list(Customer.objects.exclude(latitude__isnull=True))
    updated = []
    for start in range(0, len(customers), CHUNK):
        chunk = customers[start:start + CHUNK]
        found = reverse_geocode_batch((c.pk, float(c.latitude), float(c.longitude)) for c in chunk)
        if not found and chunk:
            log("API Adresse injoignable : adresses inchangées.")
            return 0
        for c in chunk:
            hit = found.get(str(c.pk))
            if hit and hit["distance_m"] <= MAX_DISTANCE_M and hit["postal_code"]:
                c.address, c.postal_code, c.city = hit["address"], hit["postal_code"], hit["city"]
                updated.append(c)

    with transaction.atomic():
        Customer.objects.bulk_update(updated, ["address", "postal_code", "city"], batch_size=500)
        orders = []
        by_id = {c.pk: c for c in updated}
        for order in Order.objects.filter(customer_id__in=by_id).only(
            "id", "customer_id", "delivery_address", "delivery_postal_code", "delivery_city"
        ):
            c = by_id[order.customer_id]
            order.delivery_address, order.delivery_postal_code, order.delivery_city = c.address, c.postal_code, c.city
            orders.append(order)
        Order.objects.bulk_update(orders, ["delivery_address", "delivery_postal_code", "delivery_city"], batch_size=2000)
    log(f"{len(updated)}/{len(customers)} clients et {len(orders)} commandes mis à jour avec leur adresse réelle.")
    return len(updated)


class Command(BaseCommand):
    help = "Associe à chaque client de démo l'adresse réelle de son point GPS (API Adresse)."

    def handle(self, *args, **options):
        apply_real_addresses(log=self.stdout.write)
