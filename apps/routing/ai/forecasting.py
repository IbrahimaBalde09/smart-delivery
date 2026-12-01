"""Prévision de la demande (nombre de commandes / jour) par dépôt.

Approche
--------
* série journalière continue (jours sans commande = 0) construite depuis l'historique ;
* jours de fermeture détectés automatiquement (prévision = 0, exclus de l'apprentissage) ;
* le modèle prédit un **ratio** par rapport à un niveau projeté (tendance
  linéaire amortie sur 6 semaines) : il apprend le profil hebdomadaire et
  saisonnier et reste robuste aux tendances et aux pics (fin d'année, croissance) ;
* modèle : Gradient Boosting (scikit-learn), mélangé (stacking) à la moyenne
  saisonnière « même jour des 3 dernières semaines » ; le poids du mélange est
  appris sur les périodes de calibration ;
* intervalle de prévision à 80 % par **prédiction conforme** : quantiles des
  erreurs relatives mesurées hors échantillon ;
* évaluation honnête :
    - période A (4 × 14 jours ouvrés, origines glissantes) : calibre l'intervalle ;
    - période B (28 derniers jours ouvrés) : mesure l'erreur et la couverture réelle
      de l'intervalle, comparée au naïf saisonnier « même jour, semaine dernière » ;
* importance des variables par permutation sur la période B ;
* prévision récursive sur 14 jours.

On en déduit une recommandation de flotte : nombre de véhicules nécessaires
pour absorber la demande prévue (P50 et P90).
"""

from __future__ import annotations

import hashlib
import logging
import math
import warnings
from datetime import date, timedelta

import numpy as np
import pandas as pd
from django.core.cache import cache
from django.db.models import Count, Max, Sum
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.inspection import permutation_importance

from apps.logistics.models import Depot, Order, Vehicle

logger = logging.getLogger(__name__)

FEATURES = [
    "day_of_week",
    "is_weekend",
    "doy_sin",
    "doy_cos",
    "r_same_day",
    "momentum",
]
FEATURE_LABELS = {
    "day_of_week": "Jour de la semaine",
    "is_weekend": "Week-end",
    "doy_sin": "Saisonnalité annuelle (sin)",
    "doy_cos": "Saisonnalité annuelle (cos)",
    "r_same_day": "Même jour, 3 dernières semaines (relatif)",
    "momentum": "Dynamique récente (semaine J-7 vs mois)",
}
EVAL_DAYS = 28
FOLD_DAYS = 14
CALIBRATION_FOLDS = 4
MIN_HISTORY_DAYS = 160
TREND_WEEKS = 6
TREND_DAMPING = 0.5
HORIZON_DAYS = 14
TARGET_UTILIZATION = 0.85
WEEKDAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


def day_label(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()]} {day:%d/%m}"


def _orders_queryset(depot: Depot | None):
    qs = Order.objects.exclude(status=Order.Status.CANCELLED)
    if depot is not None:
        qs = qs.filter(depot=depot)
    return qs


def daily_series(depot: Depot | None = None, until: date | None = None) -> pd.DataFrame:
    """Série journalière [orders, kg] indexée par date, jusqu'à la veille de `until`."""
    until = until or date.today()
    rows = (
        _orders_queryset(depot)
        .filter(delivery_date__lt=until)
        .values("delivery_date")
        .annotate(orders=Count("id"), kg=Sum("demand_kg"))
        .order_by("delivery_date")
    )
    df = pd.DataFrame.from_records(rows)
    if df.empty:
        return pd.DataFrame(columns=["orders", "kg"])
    df["delivery_date"] = pd.to_datetime(df["delivery_date"])
    df = df.set_index("delivery_date").asfreq("D", fill_value=0)
    df["kg"] = df["kg"].astype(float)
    df["orders"] = df["orders"].astype(float)
    return df


def closed_weekdays(series: pd.DataFrame) -> set[int]:
    """Jours de semaine quasi toujours sans commande (ex. dimanche fermé)."""
    by_day = series["orders"].groupby(series.index.dayofweek)
    return {int(day) for day, values in by_day if (values > 0).mean() < 0.1}


def _lag(values: pd.Series, dates: pd.DatetimeIndex, lag: int) -> np.ndarray:
    """Valeurs de la série à `dates - lag jours` (NaN hors historique), sans reindex pandas."""
    array = values.to_numpy(dtype=float)
    positions = (dates - values.index[0]).days.to_numpy() - lag
    out = np.full(len(dates), np.nan)
    valid = (positions >= 0) & (positions < len(array))
    out[valid] = array[positions[valid]]
    return out


def _window_mean(values: pd.Series, dates: pd.DatetimeIndex, first: int, last: int) -> np.ndarray:
    stacked = np.vstack([_lag(values, dates, k) for k in range(first, last + 1)])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # début de série : fenêtre vide
        return np.nanmean(stacked, axis=0)


def _projected_level(values: pd.Series, dates: pd.DatetimeIndex) -> np.ndarray:
    """Niveau journalier projeté à la date cible (tendance linéaire amortie).

    On calcule les moyennes des 6 semaines précédentes (J-7 à J-48), on ajuste
    une droite et on la prolonge jusqu'à la date cible avec un amortissement de
    50 % (à la manière d'un lissage de Holt amorti). Les arbres de décision ne
    savent pas extrapoler une tendance : on la leur donne.
    """
    weekly = np.vstack([_window_mean(values, dates, 7 * k, 7 * k + 6) for k in range(1, TREND_WEEKS + 1)])
    x = -np.array([7 * k + 3 for k in range(1, TREND_WEEKS + 1)], dtype=float)
    xm = x.mean()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ym = np.nanmean(weekly, axis=0)
        slope = np.nansum((x - xm)[:, None] * (weekly - ym), axis=0) / np.sum((x - xm) ** 2)
    projected = ym + TREND_DAMPING * slope * (0 - xm)
    return np.maximum(projected, 0.5 * ym)


def _features_for(dates: pd.DatetimeIndex, values: pd.Series) -> pd.DataFrame:
    """Variables explicatives pour `dates`.

    `level` = niveau projeté (tendance amortie sur 6 semaines). Tous les retards
    sont ≥ 7 jours : chaque prédiction de l'évaluation est un vrai horizon J+7.
    """
    frame = pd.DataFrame(index=dates)
    frame["day_of_week"] = dates.dayofweek
    frame["is_weekend"] = (dates.dayofweek >= 5).astype(int)
    doy = dates.dayofyear.to_numpy()
    frame["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    frame["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    level = _projected_level(values, dates)
    last_week = _window_mean(values, dates, 7, 13)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        same_day = np.nanmean(
            np.vstack([_lag(values, dates, lag) for lag in (7, 14, 21)]), axis=0
        )
    with np.errstate(divide="ignore", invalid="ignore"):
        frame["r_same_day"] = same_day / level
        frame["momentum"] = last_week / level
    frame["level"] = level
    return frame.replace([np.inf, -np.inf], np.nan)


def _training_frame(series: pd.DataFrame, closed: set[int]) -> pd.DataFrame:
    values = series["orders"]
    frame = _features_for(series.index, values)
    frame["orders"] = values
    frame = frame[~frame["day_of_week"].isin(closed) & (frame["level"] > 0)]
    return frame.dropna()


BLEND_WEIGHTS = [i / 10 for i in range(11)]


def _seasonal_mean(X: pd.DataFrame) -> np.ndarray:
    """Moyenne du même jour sur les 3 dernières semaines (référence saisonnière lissée)."""
    return (X["r_same_day"] * X["level"]).to_numpy()


class LevelModel:
    """Gradient Boosting sur le ratio demande / niveau récent."""

    def __init__(self):
        self.model = GradientBoostingRegressor(
            n_estimators=150, max_depth=2, learning_rate=0.05, subsample=0.8,
            min_samples_leaf=10, random_state=7,
        )

    def fit(self, frame: pd.DataFrame) -> "LevelModel":
        self.model.fit(frame[FEATURES], frame["orders"] / frame["level"])
        return self

    def predict_ratio(self, X: pd.DataFrame) -> np.ndarray:
        return np.clip(self.model.predict(X[FEATURES]), 0, None)

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return self.predict_ratio(X) * X["level"].to_numpy()


class _PermutationAdapter(RegressorMixin, BaseEstimator):
    """Expose `predict` en nombre de commandes pour permutation_importance."""

    def __init__(self, model: LevelModel, level: np.ndarray):
        self.model, self.level = model, level

    def fit(self, *args, **kwargs):  # requis par l'API scikit-learn, jamais appelé
        return self

    def predict(self, X):
        return self.model.predict_ratio(pd.DataFrame(X, columns=FEATURES)) * self.level


def _cache_key(depot: Depot | None) -> str:
    stamp = _orders_queryset(depot).aggregate(n=Count("id"), last=Max("created_at"))
    raw = f"{depot.pk if depot else 'all'}|{stamp['n']}|{stamp['last']}|{date.today()}"
    return "forecast:v5:" + hashlib.sha1(raw.encode()).hexdigest()


def forecast(depot: Depot | None = None) -> dict:
    """Prévision 14 jours + évaluation + recommandation de flotte (résultat mis en cache)."""
    key = _cache_key(depot)
    cached = cache.get(key)
    if cached is not None:
        return cached
    result = _forecast_uncached(depot)
    cache.set(key, result, 60 * 30)
    return result


def _forecast_uncached(depot: Depot | None) -> dict:
    today = date.today()
    series = daily_series(depot, until=today)
    history_days = len(series)

    if history_days < MIN_HISTORY_DAYS or series["orders"].sum() == 0:
        return {
            "ready": False,
            "reason": (
                f"Historique insuffisant : {history_days} jour(s) disponibles, "
                f"{MIN_HISTORY_DAYS} nécessaires. Lancez « python manage.py seed_demo » "
                "pour générer un historique de démonstration."
            ),
            "history": _history_payload(series),
        }

    closed = closed_weekdays(series)
    frame = _training_frame(series, closed)

    # ---- Période A : calibration (origines glissantes) ------------------------
    # Sert à choisir le poids du mélange ML / saisonnier et à calibrer l'intervalle.
    fold_ml, fold_sn, fold_actual = [], [], []
    for k in range(CALIBRATION_FOLDS):
        end = len(frame) - EVAL_DAYS - k * FOLD_DAYS
        fold = frame.iloc[end - FOLD_DAYS:end]
        fold_model = LevelModel().fit(frame.iloc[:end - FOLD_DAYS])
        fold_ml.append(fold_model.predict(fold))
        fold_sn.append(_seasonal_mean(fold))
        fold_actual.append(fold["orders"].to_numpy())
    fold_ml, fold_sn, fold_actual = map(np.concatenate, (fold_ml, fold_sn, fold_actual))
    weight = min(
        BLEND_WEIGHTS,
        key=lambda w: np.mean(np.abs(w * fold_ml + (1 - w) * fold_sn - fold_actual)),
    )
    blend_a = weight * fold_ml + (1 - weight) * fold_sn
    rel_a = fold_actual / np.maximum(blend_a, 1e-6) - 1
    q_low_a, q_high_a = np.quantile(rel_a, [0.1, 0.9])

    # ---- Période B : évaluation hors échantillon ------------------------------
    part_b = frame.iloc[-EVAL_DAYS:]
    model_b = LevelModel().fit(frame.iloc[:-EVAL_DAYS])
    pred = weight * model_b.predict(part_b) + (1 - weight) * _seasonal_mean(part_b)
    actual = part_b["orders"].to_numpy()
    naive = _lag(series["orders"], part_b.index, 7)
    lo, hi = pred * (1 + q_low_a), pred * (1 + q_high_a)
    mae = float(np.mean(np.abs(pred - actual)))
    mae_naive = float(np.mean(np.abs(naive - actual)))
    nonzero = actual > 0
    mape = float(np.mean(np.abs(pred[nonzero] - actual[nonzero]) / actual[nonzero]) * 100) if nonzero.any() else None
    coverage = float(np.mean((actual >= np.floor(lo)) & (actual <= np.ceil(hi))) * 100)

    perm = permutation_importance(
        _PermutationAdapter(model_b, part_b["level"].to_numpy()),
        part_b[FEATURES].to_numpy(),
        actual,
        n_repeats=10,
        random_state=7,
        scoring="neg_mean_absolute_error",
    )
    gains = np.clip(perm.importances_mean, 0, None)
    total_gain = gains.sum() or 1.0
    importances = sorted(
        (
            {"feature": FEATURE_LABELS[name], "importance": round(float(g / total_gain) * 100, 1),
             "mae_increase": round(float(g), 2)}
            for name, g in zip(FEATURES, gains)
        ),
        key=lambda item: item["importance"],
        reverse=True,
    )

    # ---- Modèle final + prévision récursive ------------------------------------
    rel_b = actual / np.maximum(pred, 1e-6) - 1
    q_low, q_high = np.quantile(np.concatenate([rel_a, rel_b]), [0.1, 0.9])
    model = LevelModel().fit(frame)
    values = series["orders"].copy()
    rows = []
    for h in range(HORIZON_DAYS):
        day = pd.Timestamp(today + timedelta(days=h))
        if day.dayofweek in closed:
            values.loc[day] = 0.0
            rows.append({"date": day.date(), "p10": 0.0, "p50": 0.0, "p90": 0.0, "closed": True})
            continue
        X = _features_for(pd.DatetimeIndex([day]), values).fillna(1.0)
        p50 = float(weight * model.predict(X)[0] + (1 - weight) * _seasonal_mean(X)[0])
        values.loc[day] = p50
        rows.append({
            "date": day.date(),
            "p10": float(max(0.0, p50 * (1 + q_low))),
            "p50": p50,
            "p90": float(max(p50, p50 * (1 + q_high))),
            "closed": False,
        })

    recent = series.iloc[-28:]
    avg_kg = float(recent["kg"].sum() / recent["orders"].sum()) if recent["orders"].sum() else 0.0

    return {
        "ready": True,
        "history": _history_payload(series.iloc[-90:]),
        "forecast": [
            {
                "date": row["date"].isoformat(),
                "label": day_label(row["date"]),
                "p10": round(row["p10"], 1),
                "p50": round(row["p50"], 1),
                "p90": round(row["p90"], 1),
                "closed": row["closed"],
            }
            for row in rows
        ],
        "backtest": {
            "days": EVAL_DAYS,
            "mae": round(mae, 2),
            "mae_naive": round(mae_naive, 2),
            "improvement_pct": round((1 - mae / mae_naive) * 100, 1) if mae_naive else None,
            "mape": round(mape, 1) if mape is not None else None,
            "coverage_pct": round(coverage, 1),
            "dates": [d.date().isoformat() for d in part_b.index],
            "actual": [int(v) for v in actual],
            "predicted": [round(float(v), 1) for v in pred],
            "low": [round(float(v), 1) for v in lo],
            "high": [round(float(v), 1) for v in hi],
            "naive": [round(float(v), 1) for v in naive],
        },
        "importances": importances,
        "avg_kg_per_order": round(avg_kg, 1),
        "fleet": _fleet_recommendation(depot, rows, avg_kg),
        "history_days": history_days,
        "closed_days": [WEEKDAYS[d] for d in sorted(closed)],
        "model": "Gradient Boosting sur niveau projeté, mélangé au profil saisonnier + intervalles conformes (80 %)",
        "ml_weight": round(float(weight) * 100),
    }


def _history_payload(series: pd.DataFrame) -> dict:
    return {
        "dates": [d.date().isoformat() for d in series.index],
        "orders": [int(v) for v in series["orders"]] if "orders" in series else [],
    }


def _fleet_recommendation(depot: Depot | None, rows: list[dict], avg_kg: float) -> list[dict]:
    vehicles = Vehicle.objects.filter(is_available=True)
    if depot is not None:
        vehicles = vehicles.filter(depot=depot)
    capacities = [float(v.capacity_kg) for v in vehicles]
    available = len(capacities)
    avg_capacity = (sum(capacities) / available) if available else 0

    booked = dict(
        _orders_queryset(depot)
        .filter(delivery_date__gte=rows[0]["date"], delivery_date__lte=rows[-1]["date"])
        .values_list("delivery_date")
        .annotate(n=Count("id"))
    )

    plan = []
    for row in rows[:7]:
        if row["closed"]:
            continue
        # Les commandes déjà reçues sont un plancher certain de la demande.
        already = booked.get(row["date"], 0)
        expected, upper = max(row["p50"], already), max(row["p90"], already)
        need_p50 = need_p90 = 0
        if avg_capacity:
            need_p50 = math.ceil(expected * avg_kg / (avg_capacity * TARGET_UTILIZATION))
            need_p90 = math.ceil(upper * avg_kg / (avg_capacity * TARGET_UTILIZATION))
        if need_p90 > available:
            level, advice = "high", f"Prévoir {need_p90 - available} véhicule(s) en renfort"
        elif need_p90 == available:
            level, advice = "medium", "Flotte au complet : aucune marge"
        else:
            level, advice = "low", f"{available - need_p90} véhicule(s) de marge"
        plan.append(
            {
                "date": row["date"].isoformat(),
                "label": day_label(row["date"]),
                "expected_orders": round(row["p50"]),
                "upper_orders": round(row["p90"]),
                "booked_orders": already,
                "expected_kg": round(expected * avg_kg),
                "vehicles_p50": need_p50,
                "vehicles_p90": need_p90,
                "vehicles_available": available,
                "level": level,
                "advice": advice,
            }
        )
    return plan
