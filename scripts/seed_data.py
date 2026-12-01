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
    Order.objects.all().delete()
    Vehicle.objects.all().delete()
    Depot.objects.all().delete()

    depot = Depot.objects.create(
        name="Dépôt Paris Nord",
        address="10 Rue de la Logistique",
        city="Paris",
        postal_code="75018",
        country="France",
        latitude=Decimal("48.892000"),
        longitude=Decimal("2.344000"),
        is_active=True,
    )

    Vehicle.objects.create(
        name="Camion 1",
        registration_number="AB-123-CD",
        capacity_kg=Decimal("1000"),
        capacity_volume_m3=Decimal("12"),
        max_stops=10,
        depot=depot,
        is_available=True,
    )

    Vehicle.objects.create(
        name="Camion 2",
        registration_number="EF-456-GH",
        capacity_kg=Decimal("800"),
        capacity_volume_m3=Decimal("10"),
        max_stops=8,
        depot=depot,
        is_available=True,
    )

    orders = [
        ("CMD-001", "Client A", "Paris", "75009", 48.876, 2.337, 120),
        ("CMD-002", "Client B", "Paris", "75010", 48.875, 2.358, 180),
        ("CMD-003", "Client C", "Paris", "75011", 48.857, 2.381, 220),
        ("CMD-004", "Client D", "Paris", "75015", 48.841, 2.300, 300),
        ("CMD-005", "Client E", "Paris", "75016", 48.863, 2.276, 150),
        ("CMD-006", "Client F", "Paris", "75013", 48.832, 2.355, 200),
        ("CMD-007", "Client G", "Paris", "75019", 48.884, 2.382, 100),
        ("CMD-008", "Client H", "Paris", "75020", 48.864, 2.398, 250),
    ]

    for ref, customer, city, postal_code, lat, lon, weight in orders:
        Order.objects.create(
            reference=ref,
            customer_name=customer,
            customer_phone="0600000000",
            delivery_address=f"Adresse {ref}",
            delivery_city=city,
            delivery_postal_code=postal_code,
            delivery_country="France",
            latitude=Decimal(str(lat)),
            longitude=Decimal(str(lon)),
            demand_kg=Decimal(str(weight)),
            volume_m3=Decimal("1.5"),
            service_time_minutes=10,
            delivery_date=date.today(),
            time_window_start=time(8, 0),
            time_window_end=time(18, 0),
            depot=depot,
            status=Order.Status.PENDING,
        )

    print("Données de test créées avec succès.")


if __name__ == "__main__":
    run()