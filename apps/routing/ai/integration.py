"""Branche les modèles d'IA sur l'optimisation : temps de service prédits et risques par arrêt."""

from __future__ import annotations

from collections import Counter

import pandas as pd

from . import registry, stop_models
from .weather import rain_for


def _minutes(t):
    return None if t is None else t.hour * 60 + t.minute


def _row(order, planned_min, rank, route_stops, leg_km, vehicle_kind, rain, history):
    n, fails, lates = history.get(order.customer_id, (0, 0, 0))
    return {
        "planned_min": planned_min,
        "tw_start_min": _minutes(order.time_window_start),
        "tw_end_min": _minutes(order.time_window_end),
        "stop_rank": rank,
        "route_stops": route_stops,
        "leg_km": leg_km,
        "rain_mm": rain,
        "weekday": order.delivery_date.weekday(),
        "service_planned": int(order.service_time_minutes),
        "weight_kg": float(order.demand_kg),
        "volume_m3": float(order.volume_m3),
        "priority": int(order.priority),
        "cust_n": n,
        "cust_fails": fails,
        "cust_lates": lates,
        "vehicle_kind": vehicle_kind,
        "segment": order.customer.segment if order.customer_id else "",
        "postal_code": order.delivery_postal_code,
    }


def predicted_service_minutes(job, orders, vehicles) -> dict[int, float]:
    """Temps de service prévus par l'IA, avant l'optimisation (contexte de tournée typique)."""
    if not registry.is_ready("late", "delay", "failure", "service") or not orders:
        return {}
    rain, _ = rain_for(job.depot, job.delivery_date)
    history = stop_models.customer_history({o.customer_id for o in orders if o.customer_id}, job.delivery_date)
    kind = Counter(v.kind for v in vehicles).most_common(1)[0][0]
    rows = []
    for order in orders:
        start, end = _minutes(order.time_window_start), _minutes(order.time_window_end)
        planned = (start + end) / 2 if start is not None and end is not None else 12 * 60
        rows.append(_row(order, planned, 8, 16, 1.5, kind, rain, history))
    predictions = stop_models.predict_stops(pd.DataFrame(rows), explain=False)
    if predictions is None:
        return {}
    return {order.pk: round(float(m), 1) for order, m in zip(orders, predictions["service"])}


def stop_predictions(job, solution, orders_by_id, vehicles_by_id) -> dict:
    """Risques IA de chaque arrêt planifié, avec leurs raisons."""
    if not registry.is_ready("late", "delay", "failure", "service"):
        return {}
    rain, _ = rain_for(job.depot, job.delivery_date)
    customer_ids = {o.customer_id for o in orders_by_id.values() if o.customer_id}
    history = stop_models.customer_history(customer_ids, job.delivery_date)
    keys, rows = [], []
    for planned in solution.routes:
        kind = vehicles_by_id[planned.vehicle_id].kind
        for rank, stop in enumerate(planned.stops, start=1):
            order = orders_by_id[stop.stop_id]
            rows.append(_row(order, stop.arrival_s / 60, rank, len(planned.stops),
                             stop.distance_from_previous_m / 1000, kind, rain, history))
            keys.append((planned.vehicle_id, stop.stop_id))
    predictions = stop_models.predict_stops(pd.DataFrame(rows), explain=True)
    if predictions is None:
        return {}
    return {
        key: {
            "ml_late_probability": round(float(row.p_late), 4),
            "ml_expected_delay": round(float(row.delay), 1),
            "ml_failure_probability": round(float(row.p_fail), 4),
            "ml_service_minutes": round(float(row.service), 1),
            "ml_reasons": row.reasons,
        }
        for key, row in zip(keys, predictions.itertuples())
    }
