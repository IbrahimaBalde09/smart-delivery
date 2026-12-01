"""Entraînement de tous les modèles d'IA (commande `train_models`, bouton du Centre IA)."""

from __future__ import annotations

import time

from django.core.cache import cache

from . import propensity, stop_models


def _summary(metrics: dict) -> str:
    keys = ("auc", "top10_capture", "mae", "mae_baseline", "daily_mae", "daily_mae_naive")
    return " · ".join(f"{k}={metrics[k]}" for k in keys if k in metrics) or str(metrics)


def train_all() -> dict[str, str]:
    started = time.perf_counter()
    results = {}
    for name, metrics in stop_models.train_all_stop_models().items():
        results[name] = _summary(metrics) if isinstance(metrics, dict) else metrics
    results["propensity"] = _summary(propensity.train())
    cache.clear()  # les prévisions en cache dépendent des modèles
    results["durée"] = f"{time.perf_counter() - started:.1f} s"
    return results
