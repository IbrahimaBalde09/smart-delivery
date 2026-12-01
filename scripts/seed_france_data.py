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


DELIVERY_DATE = date.today()


CITIES = [
    {
        "city": "Paris",
        "depot": ("Dépôt Paris", "10 Rue de Rivoli", "75004", "48.856600", "2.352200"),
        "vehicles": [("Camion Paris 1", "PA-101-AA", 900), ("Camion Paris 2", "PA-202-BB", 700)],
        "orders": [
            ("PAR-001", "Client Paris A", "25 Boulevard Saint-Germain", "75005", "48.849900", "2.345300", 120),
            ("PAR-002", "Client Paris B", "20 Rue Lafayette", "75009", "48.875800", "2.337000", 180),
            ("PAR-003", "Client Paris C", "15 Rue Oberkampf", "75011", "48.863500", "2.370800", 150),
        ],
    },
    {
        "city": "Lyon",
        "depot": ("Dépôt Lyon", "10 Boulevard Vivier-Merle", "69003", "45.760200", "4.859200"),
        "vehicles": [("Camion Lyon 1", "LY-101-AA", 900), ("Camion Lyon 2", "LY-202-BB", 700)],
        "orders": [
            ("LYO-001", "Client Lyon A", "12 Rue de la République", "69002", "45.760000", "4.835700", 150),
            ("LYO-002", "Client Lyon B", "20 Cours Lafayette", "69003", "45.763500", "4.849300", 200),
            ("LYO-003", "Client Lyon C", "1 Place Bellecour", "69002", "45.757800", "4.832000", 120),
        ],
    },
    {
        "city": "Marseille",
        "depot": ("Dépôt Marseille", "1 La Canebière", "13001", "43.296500", "5.369800"),
        "vehicles": [("Camion Marseille 1", "MA-101-AA", 900), ("Camion Marseille 2", "MA-202-BB", 700)],
        "orders": [
            ("MAR-001", "Client Marseille A", "10 Rue Paradis", "13006", "43.289600", "5.378700", 160),
            ("MAR-002", "Client Marseille B", "5 Rue de Rome", "13001", "43.294700", "5.376400", 220),
            ("MAR-003", "Client Marseille C", "20 Avenue du Prado", "13006", "43.280400", "5.387800", 130),
        ],
    },
    {
        "city": "Lille",
        "depot": ("Dépôt Lille", "1 Grand Place", "59000", "50.636600", "3.063500"),
        "vehicles": [("Camion Lille 1", "LI-101-AA", 850), ("Camion Lille 2", "LI-202-BB", 700)],
        "orders": [
            ("LIL-001", "Client Lille A", "20 Rue Nationale", "59000", "50.634500", "3.058500", 100),
            ("LIL-002", "Client Lille B", "5 Rue Faidherbe", "59000", "50.636100", "3.069200", 130),
            ("LIL-003", "Client Lille C", "10 Boulevard Vauban", "59000", "50.629900", "3.047400", 180),
        ],
    },
    {
        "city": "Bordeaux",
        "depot": ("Dépôt Bordeaux", "1 Place de la Bourse", "33000", "44.841200", "-0.569000"),
        "vehicles": [("Camion Bordeaux 1", "BO-101-AA", 900), ("Camion Bordeaux 2", "BO-202-BB", 700)],
        "orders": [
            ("BOR-001", "Client Bordeaux A", "50 Cours Victor Hugo", "33000", "44.835700", "-0.573600", 140),
            ("BOR-002", "Client Bordeaux B", "10 Rue Sainte-Catherine", "33000", "44.839600", "-0.574700", 190),
            ("BOR-003", "Client Bordeaux C", "20 Quai des Chartrons", "33000", "44.852000", "-0.571900", 160),
        ],
    },
    {
        "city": "Toulouse",
        "depot": ("Dépôt Toulouse", "1 Place du Capitole", "31000", "43.604700", "1.444200"),
        "vehicles": [("Camion Toulouse 1", "TO-101-AA", 900), ("Camion Toulouse 2", "TO-202-BB", 700)],
        "orders": [
            ("TOU-001", "Client Toulouse A", "25 Allées Jean Jaurès", "31000", "43.608600", "1.452000", 120),
            ("TOU-002", "Client Toulouse B", "10 Rue d'Alsace Lorraine", "31000", "43.604300", "1.447900", 170),
            ("TOU-003", "Client Toulouse C", "5 Avenue de Grande Bretagne", "31300", "43.601500", "1.420300", 200),
        ],
    },
    {
        "city": "Nantes",
        "depot": ("Dépôt Nantes", "1 Place Royale", "44000", "47.214000", "-1.558600"),
        "vehicles": [("Camion Nantes 1", "NA-101-AA", 850), ("Camion Nantes 2", "NA-202-BB", 700)],
        "orders": [
            ("NAN-001", "Client Nantes A", "10 Rue Crébillon", "44000", "47.213600", "-1.560000", 110),
            ("NAN-002", "Client Nantes B", "5 Quai de la Fosse", "44000", "47.210700", "-1.565900", 150),
            ("NAN-003", "Client Nantes C", "20 Boulevard Guist'hau", "44000", "47.216000", "-1.568900", 190),
        ],
    },
    {
        "city": "Strasbourg",
        "depot": ("Dépôt Strasbourg", "1 Place Kléber", "67000", "48.583900", "7.745500"),
        "vehicles": [("Camion Strasbourg 1", "ST-101-AA", 900), ("Camion Strasbourg 2", "ST-202-BB", 700)],
        "orders": [
            ("STR-001", "Client Strasbourg A", "20 Grand Rue", "67000", "48.581700", "7.742400", 125),
            ("STR-002", "Client Strasbourg B", "5 Rue des Grandes Arcades", "67000", "48.582900", "7.748400", 165),
            ("STR-003", "Client Strasbourg C", "10 Avenue de la Paix", "67000", "48.589900", "7.755300", 210),
        ],
    },
    {
        "city": "Rennes",
        "depot": ("Dépôt Rennes", "1 Place de la République", "35000", "48.109900", "-1.679400"),
        "vehicles": [("Camion Rennes 1", "RE-101-AA", 850), ("Camion Rennes 2", "RE-202-BB", 700)],
        "orders": [
            ("REN-001", "Client Rennes A", "15 Rue Saint-Michel", "35000", "48.113900", "-1.680500", 100),
            ("REN-002", "Client Rennes B", "10 Rue Le Bastard", "35000", "48.112000", "-1.679700", 135),
            ("REN-003", "Client Rennes C", "20 Boulevard de la Liberté", "35000", "48.106900", "-1.677800", 175),
        ],
    },
    {
        "city": "Montpellier",
        "depot": ("Dépôt Montpellier", "1 Place de la Comédie", "34000", "43.608600", "3.879300"),
        "vehicles": [("Camion Montpellier 1", "MO-101-AA", 900), ("Camion Montpellier 2", "MO-202-BB", 700)],
        "orders": [
            ("MON-001", "Client Montpellier A", "10 Rue Foch", "34000", "43.611200", "3.875700", 145),
            ("MON-002", "Client Montpellier B", "5 Boulevard Sarrail", "34000", "43.609800", "3.884300", 185),
            ("MON-003", "Client Montpellier C", "20 Avenue de Toulouse", "34070", "43.596800", "3.864300", 210),
        ],
    },
]


def run():
    for city_data in CITIES:
        city = city_data["city"]
        depot_name, depot_address, depot_postal_code, depot_lat, depot_lon = city_data["depot"]

        depot, _ = Depot.objects.update_or_create(
            name=depot_name,
            defaults={
                "address": depot_address,
                "city": city,
                "postal_code": depot_postal_code,
                "country": "France",
                "latitude": Decimal(depot_lat),
                "longitude": Decimal(depot_lon),
                "is_active": True,
            },
        )

        for vehicle_name, registration, capacity in city_data["vehicles"]:
            Vehicle.objects.update_or_create(
                registration_number=registration,
                defaults={
                    "name": vehicle_name,
                    "capacity_kg": Decimal(str(capacity)),
                    "capacity_volume_m3": Decimal("12"),
                    "max_stops": 10,
                    "depot": depot,
                    "is_available": True,
                },
            )

        for ref, customer, address, postal_code, lat, lon, weight in city_data["orders"]:
            Order.objects.update_or_create(
                reference=ref,
                defaults={
                    "customer_name": customer,
                    "customer_phone": "0600000000",
                    "delivery_address": address,
                    "delivery_city": city,
                    "delivery_postal_code": postal_code,
                    "delivery_country": "France",
                    "latitude": Decimal(lat),
                    "longitude": Decimal(lon),
                    "demand_kg": Decimal(str(weight)),
                    "volume_m3": Decimal("1.5"),
                    "service_time_minutes": 10,
                    "delivery_date": DELIVERY_DATE,
                    "time_window_start": time(8, 0),
                    "time_window_end": time(18, 0),
                    "depot": depot,
                    "status": Order.Status.PENDING,
                },
            )

        print(f"{city} : dépôt, véhicules et commandes créés.")

    print(f"\nDonnées multi-villes créées pour la date : {DELIVERY_DATE}")


if __name__ == "__main__":
    run()