"""Simulation d'une activité de livraison réaliste (données de démonstration).

Le simulateur produit ce qu'un vrai système enregistrerait au fil des mois :

* une base de **clients** aux habitudes différentes : réguliers (mêmes jours
  chaque semaine), fréquents, occasionnels, nouveaux clients et clients perdus ;
* les **commandes** qu'ils passent (saisonnalité, tendance, pic de fin d'année) ;
* pour chaque livraison passée, le **résultat réel** : arrivée prévue et réelle,
  retard, échec (absent, fermé…), temps passé sur place ;
* la **pluie** journalière par dépôt ;
* pour les jours à venir, seulement la part des commandes **déjà reçues**
  (plus la date est lointaine, moins on en connaît).

Les résultats suivent un mécanisme caché (heures de pointe, congestion de
quartier, pluie, rang dans la tournée, type de véhicule, propension d'absence de
chaque client…). Les modèles d'IA n'y ont pas accès : ils doivent le
réapprendre à partir des seules données observables.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from decimal import Decimal

from .demo_data import CITIES, NAMES, TRADES
from .models import Customer, DailyWeather, DeliveryOutcome, Depot, Order, Vehicle

FUTURE_DAYS = 7
CUSTOMERS_PER_CITY = {"LYO": 280, "PAR": 340, "MRS": 190}
# Part des commandes futures déjà reçues selon l'horizon (J0 … J+6)
BOOKED_SHARE = [1.0, 0.75, 0.55, 0.40, 0.30, 0.22, 0.15]
LUNCH_CLOSED = {"Bureau", "Salon", "Opticien", "Librairie", "Atelier"}
SLOW_SERVICE = {"Restaurant": 1.25, "Clinique": 1.3, "Brasserie": 1.2, "Bureau": 1.1}
WINDOWS = {
    "none": (None, None),
    "morning": (time(8, 0), time(12, 0)),
    "afternoon": (time(13, 30), time(17, 30)),
}


@dataclass
class SimCustomer:
    obj: Customer
    city: dict
    weekday_prob: list[float]
    start: int
    end: int
    mean_kg: float
    window: str
    tight_start: int
    absence: float
    service_minutes: int
    service_factor: float
    priority: int
    orders: list = field(default_factory=list)


def _minutes(t: time | None) -> int | None:
    return None if t is None else t.hour * 60 + t.minute


def _time(minutes: float) -> time:
    minutes = int(max(0, min(minutes, 24 * 60 - 1)))
    return time(minutes // 60, minutes % 60)


def _haversine(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def demand_multiplier(day: date, offset: int, history_days: int) -> float:
    if day.weekday() == 6:
        return 0.0
    trend = 1 + 0.0012 * (offset + history_days)
    season = 1 + 0.10 * math.sin(2 * math.pi * (day.timetuple().tm_yday - 80) / 365.25)
    peak_center = date(day.year if day.month > 6 else day.year - 1, 12, 12)
    peak = 1 + 0.18 * math.exp(-(((day - peak_center).days / 22) ** 2))
    return trend * season * peak


class DemoSimulator:
    def __init__(self, seed: int = 2026, history_days: int = 210, scale: float = 1.0, today: date | None = None):
        self.rng = random.Random(seed)
        self.history_days = history_days
        self.scale = scale
        self.today = today or date.today()
        self.stats = {}

    # ------------------------------------------------------------------ API
    def run(self, log=print) -> dict:
        for city in CITIES:
            depot = self._depot(city)
            fleet_kinds = self._fleet(city, depot)
            congestion = self._congestion(city)
            rain = self._weather(depot)
            customers = self._customers(city, depot)
            orders, outcomes = self._activity(city, depot, customers, fleet_kinds, congestion, rain)
            log(
                f"{depot.name} : {len(customers)} clients, {len(orders)} commandes, "
                f"{len(outcomes)} livraisons historisées."
            )
        return self.stats

    # ------------------------------------------------------------ référentiel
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
        kinds = []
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
            if kind != "bike":
                kinds.append(kind)
        return kinds

    def _congestion(self, city):
        """Retard moyen propre à chaque quartier (minutes) : inconnu des modèles."""
        result = {}
        for postal, *_ in city["zones"]:
            dense = postal.startswith("750") or postal in {"69002", "69003", "13001", "13006"}
            result[postal] = self.rng.uniform(3, 8) if dense else self.rng.uniform(0, 3)
        return result

    def _weather(self, depot):
        rain = {}
        rows = []
        for offset in range(-self.history_days, FUTURE_DAYS):
            day = self.today + timedelta(days=offset)
            wet_season = day.month in (10, 11, 12, 1, 2, 3)
            mm = round(self.rng.expovariate(1 / 5), 1) if self.rng.random() < (0.42 if wet_season else 0.28) else 0.0
            rain[day] = mm
            rows.append(DailyWeather(depot=depot, date=day, rain_mm=mm, source="simulation"))
        DailyWeather.objects.bulk_create(rows, ignore_conflicts=True)
        return rain

    def _customers(self, city, depot):
        rng = self.rng
        n = max(8, round(CUSTOMERS_PER_CITY[city["code"]] * self.scale))
        sigma_deg = city["sigma_km"] / 111
        customers = []
        for i in range(n):
            postal, town, lat, lon, streets = rng.choice(city["zones"])
            trade = rng.choice(TRADES)
            c_lat = lat + rng.gauss(0, sigma_deg)
            c_lon = lon + rng.gauss(0, sigma_deg / math.cos(math.radians(lat)))
            obj = Customer(
                code=f"{city['code']}-C{i + 1:04d}",
                name=f"{trade} {rng.choice(NAMES)}",
                segment=trade,
                phone=f"06 00 {rng.randint(10, 99)} {rng.randint(10, 99)} {rng.randint(10, 99)}",
                address=f"{rng.randint(1, 180)} {rng.choice(streets)}",
                postal_code=postal,
                city=town,
                latitude=Decimal(f"{c_lat:.6f}"),
                longitude=Decimal(f"{c_lon:.6f}"),
                depot=depot,
            )

            # Habitudes de commande
            r = rng.random()
            prob = [0.0] * 7
            if r < 0.30:  # régulier : 1 ou 2 jours fixes
                for d in rng.sample(range(5), rng.choice([1, 1, 2])):
                    prob[d] = rng.uniform(0.75, 0.95)
                if rng.random() < 0.2:
                    prob[5] = rng.uniform(0.5, 0.8)
                prob = [p if p else 0.01 for p in prob[:6]] + [0.0]
            elif r < 0.45:  # fréquent
                base = rng.uniform(0.35, 0.65)
                prob = [base * rng.uniform(0.85, 1.15) for _ in range(5)] + [base * 0.4, 0.0]
            else:  # occasionnel
                base = rng.uniform(0.02, 0.09)
                prob = [base] * 5 + [base * 0.6, 0.0]

            lifecycle = rng.random()
            start, end = -self.history_days, FUTURE_DAYS
            if lifecycle < 0.12:
                start = rng.randint(-self.history_days // 2, -10)
            elif lifecycle < 0.20:
                end = rng.randint(-self.history_days + 30, -5)

            w = rng.random()
            window = "none" if w < 0.45 else "morning" if w < 0.70 else "afternoon" if w < 0.90 else "tight"
            difficult = rng.random() < 0.10
            customers.append(
                SimCustomer(
                    obj=obj,
                    city=city,
                    weekday_prob=prob,
                    start=start,
                    end=end,
                    mean_kg=min(300.0, rng.lognormvariate(math.log(40), 0.6)),
                    window=window,
                    tight_start=rng.choice([9, 10, 11, 14, 15]),
                    absence=rng.betavariate(2, 8) if difficult else rng.betavariate(1.2, 40),
                    service_minutes=rng.choice([5, 8, 10, 10, 12, 15]),
                    service_factor=SLOW_SERVICE.get(trade, 1.0),
                    priority=3 if rng.random() < 0.03 else 2 if rng.random() < 0.10 else 1,
                )
            )
        Customer.objects.bulk_create([c.obj for c in customers])
        return customers

    # ------------------------------------------------------------- activité
    def _window(self, c: SimCustomer):
        if self.rng.random() < 0.2:  # 20 % des commandes dérogent à l'habitude
            return self.rng.choice(list(WINDOWS.values()))
        if c.window == "tight":
            return time(c.tight_start, 0), time(c.tight_start + 2, 0)
        return WINDOWS[c.window]

    def _activity(self, city, depot, customers, fleet_kinds, congestion, rain):
        rng = self.rng
        orders, meta = [], []
        for offset in range(-self.history_days, FUTURE_DAYS):
            day = self.today + timedelta(days=offset)
            mult = demand_multiplier(day, offset, self.history_days)
            if mult == 0:
                continue
            counter = 0
            for c in customers:
                if not (c.start <= offset < c.end):
                    continue
                if rng.random() >= min(0.97, c.weekday_prob[day.weekday()] * mult):
                    continue
                if offset >= 0 and rng.random() >= BOOKED_SHARE[offset]:
                    continue  # commande pas encore reçue
                counter += 1
                weight = max(2.0, c.mean_kg * rng.lognormvariate(0, 0.35))
                start, end = self._window(c)
                orders.append(
                    Order(
                        reference=f"{city['code']}-{day:%y%m%d}-{counter:03d}",
                        customer=c.obj,
                        customer_name=c.obj.name,
                        customer_phone=c.obj.phone,
                        delivery_address=c.obj.address,
                        delivery_city=c.obj.city,
                        delivery_postal_code=c.obj.postal_code,
                        latitude=c.obj.latitude,
                        longitude=c.obj.longitude,
                        demand_kg=Decimal(f"{weight:.1f}"),
                        volume_m3=Decimal(f"{max(0.05, weight / 160 * rng.uniform(0.7, 1.4)):.2f}"),
                        service_time_minutes=c.service_minutes,
                        delivery_date=day,
                        time_window_start=start,
                        time_window_end=end,
                        priority=c.priority,
                        status=Order.Status.DELIVERED if offset < 0 else Order.Status.PENDING,
                        depot=depot,
                    )
                )
                meta.append(c)

        Order.objects.bulk_create(orders, batch_size=2000)
        outcomes = self._outcomes(city, depot, orders, meta, fleet_kinds, congestion, rain)
        DeliveryOutcome.objects.bulk_create(outcomes, batch_size=2000)
        return orders, outcomes

    def _outcomes(self, city, depot, orders, meta, fleet_kinds, congestion, rain):
        """Reconstitue les tournées passées et ce qui s'y est réellement produit."""
        rng = self.rng
        depot_pos = (float(depot.latitude), float(depot.longitude))
        by_day: dict[date, list] = {}
        for order, c in zip(orders, meta):
            if order.delivery_date < self.today:
                by_day.setdefault(order.delivery_date, []).append((order, c))

        outcomes = []
        for day, items in by_day.items():
            planned = []
            for order, c in items:
                lo = _minutes(order.time_window_start) or 8 * 60 + 30
                hi = (_minutes(order.time_window_end) or 17 * 60) - 20
                planned.append((rng.uniform(lo, max(lo + 5, hi)), order, c))
            planned.sort(key=lambda x: x[0])

            # Découpe en tournées par secteur angulaire, puis par heure prévue
            def angle(item):
                o = item[1]
                return math.atan2(float(o.latitude) - depot_pos[0], float(o.longitude) - depot_pos[1])

            n_routes = max(1, round(len(planned) / rng.uniform(13, 19)))
            planned.sort(key=angle)
            size = math.ceil(len(planned) / n_routes)
            for r in range(n_routes):
                chunk = sorted(planned[r * size:(r + 1) * size], key=lambda x: x[0])
                kind = rng.choice(fleet_kinds)
                previous = depot_pos
                for rank, (t_plan, order, c) in enumerate(chunk, start=1):
                    pos = (float(order.latitude), float(order.longitude))
                    leg = _haversine(previous, pos) * 1.3
                    previous = pos
                    outcomes.append(self._outcome(city, day, order, c, t_plan, rank, len(chunk), leg, kind,
                                                  congestion, rain.get(day, 0.0)))
        return outcomes

    def _outcome(self, city, day, order, c, t_plan, rank, route_stops, leg, kind, congestion, rain_mm):
        rng = self.rng
        hour = t_plan / 60
        rush = 1 if (7.5 <= hour < 9.5 or 16.5 <= hour < 19) else 0
        weight = float(order.demand_kg)
        vehicle = {"truck": 5 + (3 if city["code"] == "PAR" else 0), "van": 1, "ev": 0, "bike": -2}[kind]
        mu = (
            -13 + 9 * rush + 0.5 * rank + 1.6 * rain_mm + congestion[order.delivery_postal_code]
            + vehicle + (2 if day.weekday() == 4 else 0) + 0.9 * leg + 1.2 * weight / 100
        )
        delay = round(mu + rng.gauss(0, 5) + rng.expovariate(1 / 6) - 6)
        actual = max(6 * 60, t_plan + delay)
        tw_end = _minutes(order.time_window_end)
        late = delay > 15 or (tw_end is not None and actual > tw_end)

        p_fail = c.absence
        lunch = 12 <= actual / 60 < 14
        if lunch and c.obj.segment in LUNCH_CLOSED:
            p_fail += 0.12
        if tw_end is None:
            p_fail += 0.03
        if rain_mm > 4:
            p_fail += 0.02
        if order.priority == 3:
            p_fail *= 0.5
        failed = rng.random() < min(0.9, p_fail)
        reason = ""
        if failed:
            if lunch and c.obj.segment in LUNCH_CLOSED:
                reason = DeliveryOutcome.FailureReason.CLOSED
            else:
                reason = rng.choices(
                    [DeliveryOutcome.FailureReason.ABSENT, DeliveryOutcome.FailureReason.REFUSED,
                     DeliveryOutcome.FailureReason.ACCESS],
                    weights=[0.75, 0.13, 0.12],
                )[0]

        service = (
            c.service_minutes * c.service_factor * (1 + weight / 350) * rng.lognormvariate(0, 0.25)
            + (3 if city["code"] == "PAR" else 0) - (1 if kind == "bike" else 0)
        )
        return DeliveryOutcome(
            order=order,
            planned_arrival=_time(t_plan),
            actual_arrival=_time(actual),
            delay_minutes=int(delay),
            is_late=late,
            failed=failed,
            failure_reason=reason,
            actual_service_minutes=round(max(2.0, service if not failed else service * 0.3), 1),
            stop_rank=rank,
            route_stops=route_stops,
            leg_km=round(leg, 2),
            vehicle_kind=kind,
            rain_mm=rain_mm,
        )
