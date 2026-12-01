"""Vue « commandes à anticiper » : déjà reçues + attendues (IA), par client et par quartier."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date

from django.db.models import Avg, Count, Max

from apps.logistics.models import Customer, Depot, Order

from . import propensity

WEEKDAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


def _window_label(start, end):
    if not start and not end:
        return "Journée"
    return f"{start:%H:%M} – {end:%H:%M}" if start and end else "—"


def anticipation(depot: Depot, target: date, min_probability: float = 0.15) -> dict | None:
    from django.core.cache import cache

    from apps.routing.models import MLModel

    model = MLModel.objects.filter(name="propensity").values_list("trained_at", flat=True).first()
    stamp = Order.objects.filter(depot=depot).aggregate(n=Count("id"), last=Max("created_at"))
    key = f"anticipation:{depot.pk}:{target}:{date.today()}:{stamp['n']}:{stamp['last']}:{model}".replace(" ", "_")
    cached = cache.get(key)
    if cached is not None:
        return cached
    result = _anticipation(depot, target, min_probability)
    if result is not None:
        cache.set(key, result, 15 * 60)
    return result


def _anticipation(depot: Depot, target: date, min_probability: float) -> dict | None:
    result = propensity.predict(depot, target)
    if result is None:
        return None
    probs, booked = result["probabilities"], result["booked"]

    customers = {c.pk: c for c in Customer.objects.filter(depot=depot)}
    stats = {
        row["customer_id"]: row
        for row in Order.objects.filter(customer__depot=depot, delivery_date__lt=date.today())
        .values("customer_id")
        .annotate(n=Count("id"), kg=Avg("demand_kg"), last=Max("delivery_date"))
    }

    expected_extra = sum(p for cid, p in probs.items() if cid not in booked)
    variance = sum(p * (1 - p) for cid, p in probs.items() if cid not in booked)
    booked_count = result["booked_count"]

    # Habitudes : jours et créneaux les plus fréquents (sur les candidats affichés)
    candidates = sorted(
        ((cid, p) for cid, p in probs.items() if cid not in booked and p >= min_probability),
        key=lambda x: x[1], reverse=True,
    )
    ids = [cid for cid, _ in candidates[:150]]
    habits_days, habits_windows = defaultdict(Counter), defaultdict(Counter)
    for cid, d, ws, we in Order.objects.filter(customer_id__in=ids).values_list(
        "customer_id", "delivery_date", "time_window_start", "time_window_end"
    ):
        habits_days[cid][d.weekday()] += 1
        habits_windows[cid][_window_label(ws, we)] += 1

    rows = []
    for cid, p in candidates[:150]:
        c, s = customers[cid], stats.get(cid, {})
        days = [WEEKDAYS[d] for d, _ in habits_days[cid].most_common(2)]
        rows.append({
            "customer": c,
            "probability": round(p, 3),
            "expected_kg": round(float(s.get("kg") or 0), 1),
            "orders": s.get("n", 0),
            "last_order": s.get("last"),
            "usual_days": ", ".join(days),
            "usual_window": habits_windows[cid].most_common(1)[0][0] if habits_windows[cid] else "—",
        })

    # Par quartier
    zones = defaultdict(lambda: {"booked": 0, "expected": 0.0, "lat": [], "lon": [], "city": ""})
    for o in Order.objects.filter(depot=depot, delivery_date=target).exclude(status=Order.Status.CANCELLED):
        zones[o.delivery_postal_code]["booked"] += 1
    for cid, p in probs.items():
        c = customers.get(cid)
        if c is None:
            continue
        z = zones[c.postal_code]
        z["city"] = c.city
        z["lat"].append(float(c.latitude))
        z["lon"].append(float(c.longitude))
        if cid not in booked:
            z["expected"] += p
    zone_rows = sorted(
        (
            {
                "postal_code": code, "city": z["city"], "booked": z["booked"], "expected": round(z["expected"], 1),
                "total": round(z["booked"] + z["expected"], 1),
                "lat": sum(z["lat"]) / len(z["lat"]) if z["lat"] else None,
                "lon": sum(z["lon"]) / len(z["lon"]) if z["lon"] else None,
            }
            for code, z in zones.items()
        ),
        key=lambda z: z["total"], reverse=True,
    )

    sd = math.sqrt(variance)
    total = booked_count + expected_extra
    return {
        "target": target,
        "horizon": result["horizon"],
        "booked": booked_count,
        "expected_extra": round(expected_extra, 1),
        "expected_total": round(total, 1),
        "interval": (max(booked_count, round(total - 1.28 * sd)), round(total + 1.28 * sd)),
        "expected_kg": round(sum(r["expected_kg"] * r["probability"] for r in rows), 0),
        "customers": rows,
        "zones": zone_rows,
        "known_customers": len(probs),
    }
