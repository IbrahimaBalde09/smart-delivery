"""Génère un jeu de données de démonstration réaliste (fictif).

* 3 dépôts (Lyon, Paris, Marseille) avec une flotte hétérogène ;
* ~7 mois d'historique de livraisons (saisonnalité hebdomadaire et annuelle,
  tendance, bruit de Poisson) pour entraîner le modèle de prévision ;
* des commandes à planifier pour aujourd'hui et les 6 prochains jours,
  avec créneaux horaires, priorités, poids et volumes variés.

Toutes les entreprises et tous les numéros sont fictifs.

    python manage.py seed_demo --reset
"""

from __future__ import annotations

import math
import random
from datetime import date, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.logistics.models import Depot, Order, Vehicle
from apps.routing.models import OptimizationJob

HISTORY_DAYS = 210
FUTURE_DAYS = 7
WEEKDAY_FACTOR = [1.0, 1.05, 1.1, 1.05, 1.25, 0.55, 0.0]  # dimanche fermé

CITIES = [
    {
        "code": "LYO",
        "base": 38,
        "sigma_km": 0.8,
        "depot": ("Hub Lyon Gerland", "40 Rue de Gerland", "69007", "Lyon", 45.7330, 4.8340),
        "fleet": [
            ("Porteur 19 t · Lyon", "GD-101-LY", "truck", 3500, 22, 28, 0.62, 95, 290),
            ("Porteur 12 t · Lyon", "GD-102-LY", "truck", 2800, 18, 26, 0.58, 90, 270),
            ("Fourgon 20 m³ · Lyon A", "FG-201-LY", "van", 1200, 14, 20, 0.38, 60, 190),
            ("Fourgon 20 m³ · Lyon B", "FG-202-LY", "van", 1200, 14, 20, 0.38, 60, 190),
            ("Fourgon 12 m³ · Lyon", "FG-203-LY", "van", 1000, 11, 18, 0.35, 55, 175),
            ("e-Utilitaire · Lyon", "EV-301-LY", "ev", 900, 8, 14, 0.16, 55, 0),
            ("Vélo cargo · Lyon", "VC-401-LY", "bike", 180, 1.5, 10, 0.05, 35, 0),
        ],
        "zones": [
            ("69002", "Lyon", 45.7597, 4.8320, ["Rue de la République", "Rue Victor Hugo", "Rue Mercière"]),
            ("69003", "Lyon", 45.7605, 4.8570, ["Rue Garibaldi", "Cours Lafayette", "Rue Paul Bert"]),
            ("69004", "Lyon", 45.7743, 4.8318, ["Boulevard de la Croix-Rousse", "Grande Rue de la Croix-Rousse"]),
            ("69100", "Villeurbanne", 45.7665, 4.8800, ["Cours Émile Zola", "Avenue Henri Barbusse"]),
            ("69007", "Lyon", 45.7420, 4.8410, ["Avenue Jean Jaurès", "Rue de Marseille"]),
            ("69008", "Lyon", 45.7450, 4.8700, ["Avenue des Frères Lumière", "Rue Antoine Lumière"]),
            ("69009", "Lyon", 45.7740, 4.8050, ["Rue de Bourgogne", "Rue Marietton"]),
            ("69500", "Bron", 45.7380, 4.9130, ["Avenue Franklin Roosevelt", "Boulevard Pinel"]),
            ("69200", "Vénissieux", 45.6970, 4.8860, ["Avenue Jean Jaurès", "Boulevard Ambroise Croizat"]),
            ("69300", "Caluire-et-Cuire", 45.7960, 4.8460, ["Avenue Général de Gaulle", "Montée des Soldats"]),
            ("69600", "Oullins", 45.7150, 4.8080, ["Grande Rue", "Rue de la République"]),
        ],
    },
    {
        "code": "PAR",
        "base": 46,
        "sigma_km": 0.6,
        "depot": ("Hub Paris Ivry", "15 Quai Marcel Boyer", "94200", "Ivry-sur-Seine", 48.8195, 2.3925),
        "fleet": [
            ("Porteur 19 t · Paris", "GD-101-PA", "truck", 3500, 22, 26, 0.65, 100, 290),
            ("Fourgon 20 m³ · Paris A", "FG-201-PA", "van", 1200, 14, 20, 0.40, 62, 190),
            ("Fourgon 20 m³ · Paris B", "FG-202-PA", "van", 1200, 14, 20, 0.40, 62, 190),
            ("Fourgon 20 m³ · Paris C", "FG-203-PA", "van", 1200, 14, 20, 0.40, 62, 190),
            ("e-Utilitaire · Paris A", "EV-301-PA", "ev", 900, 8, 16, 0.17, 58, 0),
            ("e-Utilitaire · Paris B", "EV-302-PA", "ev", 900, 8, 16, 0.17, 58, 0),
            ("Vélo cargo · Paris", "VC-401-PA", "bike", 180, 1.5, 10, 0.05, 35, 0),
        ],
        "zones": [
            ("75011", "Paris", 48.8590, 2.3790, ["Rue Oberkampf", "Boulevard Voltaire"]),
            ("75015", "Paris", 48.8410, 2.2990, ["Rue de Vaugirard", "Rue de la Convention"]),
            ("75018", "Paris", 48.8920, 2.3440, ["Rue Ordener", "Rue Marcadet"]),
            ("75013", "Paris", 48.8290, 2.3620, ["Avenue d'Italie", "Rue de Tolbiac"]),
            ("75009", "Paris", 48.8760, 2.3380, ["Rue La Fayette", "Rue des Martyrs"]),
            ("75020", "Paris", 48.8650, 2.3990, ["Rue des Pyrénées", "Rue de Belleville"]),
            ("75017", "Paris", 48.8850, 2.3080, ["Avenue de Clichy", "Rue de Lévis"]),
            ("75005", "Paris", 48.8450, 2.3500, ["Rue Mouffetard", "Boulevard Saint-Germain"]),
            ("93100", "Montreuil", 48.8610, 2.4420, ["Rue de Paris", "Boulevard Rouget de Lisle"]),
            ("92100", "Boulogne-Billancourt", 48.8350, 2.2420, ["Route de la Reine", "Boulevard Jean Jaurès"]),
        ],
    },
    {
        "code": "MRS",
        "base": 26,
        "sigma_km": 0.5,
        "depot": ("Hub Marseille Arenc", "8 Boulevard de Paris", "13002", "Marseille", 43.3125, 5.3700),
        "fleet": [
            ("Porteur 12 t · Marseille", "GD-101-MA", "truck", 2800, 18, 24, 0.60, 92, 270),
            ("Fourgon 20 m³ · Marseille A", "FG-201-MA", "van", 1200, 14, 20, 0.38, 60, 190),
            ("Fourgon 20 m³ · Marseille B", "FG-202-MA", "van", 1200, 14, 20, 0.38, 60, 190),
            ("e-Utilitaire · Marseille", "EV-301-MA", "ev", 900, 8, 14, 0.16, 55, 0),
        ],
        "zones": [
            ("13001", "Marseille", 43.2985, 5.3800, ["La Canebière", "Rue de Rome"]),
            ("13006", "Marseille", 43.2880, 5.3820, ["Rue Paradis", "Cours Julien"]),
            ("13008", "Marseille", 43.2640, 5.3920, ["Avenue du Prado", "Avenue de Mazargues"]),
            ("13005", "Marseille", 43.2930, 5.3980, ["Boulevard Baille", "Rue Saint-Pierre"]),
            ("13004", "Marseille", 43.3060, 5.4000, ["Boulevard de la Blancarde", "Avenue des Chartreux"]),
            ("13010", "Marseille", 43.2770, 5.4230, ["Boulevard Romain Rolland", "Boulevard Mireille Lauze"]),
            ("13013", "Marseille", 43.3360, 5.4300, ["Avenue de Château-Gombert", "Boulevard Bara"]),
            ("13009", "Marseille", 43.2560, 5.4100, ["Boulevard du Redon", "Avenue de Luminy"]),
        ],
    },
]

TRADES = [
    "Boulangerie", "Pharmacie", "Épicerie", "Restaurant", "Fleuriste", "Librairie",
    "Cave", "Opticien", "Bureau", "Atelier", "Salon", "Brasserie", "Quincaillerie", "Clinique",
]
NAMES = [
    "Martin", "Bernard", "Dubois", "Moreau", "Laurent", "Lefèvre", "Girard", "Rousseau",
    "Fontaine", "Chevalier", "Garnier", "Faure", "Mercier", "Blanc", "Guerin", "Perrin",
    "Morel", "Lambert", "Bonnet", "Durand", "Petit", "Roux", "Vincent", "Fournier",
]


class Command(BaseCommand):
    help = "Génère des données de démonstration (dépôts, flotte, historique, commandes à planifier)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Supprime d'abord toutes les données métier.")
        parser.add_argument("--seed", type=int, default=2026)

    @transaction.atomic
    def handle(self, *args, **options):
        rng = random.Random(options["seed"])
        if options["reset"]:
            OptimizationJob.objects.all().delete()
            Order.objects.all().delete()
            Vehicle.objects.all().delete()
            Depot.objects.all().delete()
            self.stdout.write("Données existantes supprimées.")

        today = date.today()
        total = 0
        for city in CITIES:
            depot = self._depot(city)
            self._fleet(city, depot)
            orders = []
            for offset in range(-HISTORY_DAYS, FUTURE_DAYS):
                day = today + timedelta(days=offset)
                n = self._daily_count(rng, city["base"], day, offset)
                status = Order.Status.DELIVERED if offset < 0 else Order.Status.PENDING
                for i in range(n):
                    orders.append(self._order(rng, city, depot, day, i, status))
            Order.objects.bulk_create(orders, batch_size=1000)
            total += len(orders)
            pending = sum(1 for o in orders if o.delivery_date == today)
            self.stdout.write(f"{depot.name} : {len(orders)} commandes ({pending} à planifier aujourd'hui).")

        self.stdout.write(self.style.SUCCESS(f"{total} commandes générées."))

    # ------------------------------------------------------------------
    def _depot(self, city):
        name, address, postal, town, lat, lon = city["depot"]
        depot, _ = Depot.objects.update_or_create(
            name=name,
            defaults={
                "address": address, "postal_code": postal, "city": town, "country": "France",
                "latitude": Decimal(f"{lat:.6f}"), "longitude": Decimal(f"{lon:.6f}"),
                "opening_time": time(6, 30), "closing_time": time(20, 30), "is_active": True,
            },
        )
        return depot

    def _fleet(self, city, depot):
        for name, reg, kind, kg, m3, stops, per_km, fixed, co2 in city["fleet"]:
            shift = (time(7, 0), time(17, 0)) if kind == "truck" else (time(8, 0), time(18, 30))
            Vehicle.objects.update_or_create(
                registration_number=reg,
                defaults={
                    "name": name, "kind": kind, "depot": depot,
                    "capacity_kg": Decimal(kg), "capacity_volume_m3": Decimal(str(m3)),
                    "max_stops": stops, "cost_per_km": Decimal(str(per_km)), "fixed_cost": Decimal(fixed),
                    "co2_g_per_km": co2, "shift_start": shift[0], "shift_end": shift[1], "is_available": True,
                },
            )

    @staticmethod
    def _daily_count(rng, base, day, offset):
        weekday = WEEKDAY_FACTOR[day.weekday()]
        if weekday == 0:
            return 0
        trend = 1 + 0.0012 * (offset + HISTORY_DAYS)
        season = 1 + 0.12 * math.sin(2 * math.pi * (day.timetuple().tm_yday - 80) / 365.25)
        # Pic progressif de fin d'année, centré sur le 12 décembre
        peak_center = date(day.year if day.month > 6 else day.year - 1, 12, 12)
        peak = 1 + 0.18 * math.exp(-(((day - peak_center).days / 22) ** 2))
        lam = base * weekday * trend * season * peak
        # Tirage de Poisson (Knuth pour petits λ, approximation normale au-delà)
        if lam > 30:
            return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
        threshold, k, p = math.exp(-lam), 0, 1.0
        while p > threshold:
            k += 1
            p *= rng.random()
        return k - 1

    def _order(self, rng, city, depot, day, i, status):
        postal, town, lat, lon, streets = rng.choice(city["zones"])
        sigma_deg = city["sigma_km"] / 111
        o_lat = lat + rng.gauss(0, sigma_deg)
        o_lon = lon + rng.gauss(0, sigma_deg / math.cos(math.radians(lat)))
        weight = min(450.0, max(3.0, rng.lognormvariate(math.log(45), 0.8)))
        volume = max(0.05, weight / 160 * rng.uniform(0.7, 1.4))

        r = rng.random()
        if r < 0.45:
            window = (None, None)
        elif r < 0.70:
            window = (time(8, 0), time(12, 0))
        elif r < 0.90:
            window = (time(13, 30), time(17, 30))
        else:
            start = rng.choice([9, 10, 11, 14, 15])
            window = (time(start, 0), time(start + 2, 0))

        p = rng.random()
        priority = Order.Priority.CRITICAL if p < 0.02 else Order.Priority.HIGH if p < 0.10 else Order.Priority.NORMAL
        trade = rng.choice(TRADES)
        return Order(
            reference=f"{city['code']}-{day:%y%m%d}-{i + 1:03d}",
            customer_name=f"{trade} {rng.choice(NAMES)}",
            customer_phone=f"06 00 00 {rng.randint(10, 99)} {rng.randint(10, 99)}",
            delivery_address=f"{rng.randint(1, 180)} {rng.choice(streets)}",
            delivery_city=town,
            delivery_postal_code=postal,
            latitude=Decimal(f"{o_lat:.6f}"),
            longitude=Decimal(f"{o_lon:.6f}"),
            demand_kg=Decimal(f"{weight:.1f}"),
            volume_m3=Decimal(f"{volume:.2f}"),
            service_time_minutes=rng.choice([5, 8, 10, 10, 12, 15]),
            delivery_date=day,
            time_window_start=window[0],
            time_window_end=window[1],
            priority=priority,
            status=status,
            depot=depot,
        )
