import os
import sys
from datetime import date, time
from decimal import Decimal
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

from apps.logistics.models import Depot, Vehicle, Order


def run():
    delivery_date = date.today()

    depot, _ = Depot.objects.update_or_create(
        name="Dépôt Lyon Part-Dieu",
        defaults={
            "address": "10 Boulevard Vivier-Merle",
            "city": "Lyon",
            "postal_code": "69003",
            "country": "France",
            "latitude": Decimal("45.760200"),
            "longitude": Decimal("4.859200"),
            "is_active": True,
        },
    )

    vehicles = [
        ("Camion Lyon 1", "LY-101-AA", 900, 12),
        ("Camion Lyon 2", "LY-202-BB", 700, 10),
    ]

    for name, reg, capacity, volume in vehicles:
        Vehicle.objects.update_or_create(
            registration_number=reg,
            defaults={
                "name": name,
                "capacity_kg": Decimal(str(capacity)),
                "capacity_volume_m3": Decimal(str(volume)),
                "max_stops": 10,
                "depot": depot,
                "is_available": True,
            },
        )

    orders = [
        ("LYON-001", "Client Lyon A", "Place Bellecour", "69002", 45.757800, 4.832000, 120),
        ("LYON-002", "Client Lyon B", "Croix-Rousse", "69004", 45.779700, 4.827800, 160),
        ("LYON-003", "Client Lyon C", "Vieux Lyon", "69005", 45.762000, 4.827000, 100),
        ("LYON-004", "Client Lyon D", "Confluence", "69002", 45.741500, 4.815600, 220),
        ("LYON-005", "Client Lyon E", "Gerland", "69007", 45.728900, 4.830700, 180),
        ("LYON-006", "Client Lyon F", "Villeurbanne", "69100", 45.771900, 4.890200, 140),
        ("LYON-007", "Client Lyon G", "Monplaisir", "69008", 45.745300, 4.872000, 200),
        ("LYON-008", "Client Lyon H", "Vaise", "69009", 45.779500, 4.804200, 130),
    ]

    for ref, customer, address, postal_code, lat, lon, weight in orders:
        Order.objects.update_or_create(
            reference=ref,
            defaults={
                "customer_name": customer,
                "customer_phone": "0600000000",
                "delivery_address": address,
                "delivery_city": "Lyon",
                "delivery_postal_code": postal_code,
                "delivery_country": "France",
                "latitude": Decimal(str(lat)),
                "longitude": Decimal(str(lon)),
                "demand_kg": Decimal(str(weight)),
                "volume_m3": Decimal("1.5"),
                "service_time_minutes": 10,
                "delivery_date": delivery_date,
                "time_window_start": time(8, 0),
                "time_window_end": time(18, 0),
                "depot": depot,
                "status": Order.Status.PENDING,
            },
        )

    print(f"Données Lyon créées pour la date : {delivery_date}")
    print("Dépôt : Dépôt Lyon Part-Dieu")
    print("Véhicules : 2")
    print("Commandes : 8")


if __name__ == "__main__":
    run()