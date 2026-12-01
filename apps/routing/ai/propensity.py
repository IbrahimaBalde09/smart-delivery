"""Commandes probables : probabilité que chaque client commande un jour donné.

Pour chaque couple (client, jour cible J), avec un horizon h de 1 à 7 jours,
on ne regarde que ce qui était connu à J-h : fréquence de commande du client
le même jour de la semaine, rythme sur 4 et 13 semaines, nombre de jours
depuis la dernière commande, ancienneté, activité, dépôt, saison.

Le modèle (Gradient Boosting) est évalué sur les 28 derniers jours :
AUC, calibration, et surtout erreur sur le **nombre total de commandes par
jour** (somme des probabilités), comparée à la référence « même jour la
semaine dernière ».

En production, on obtient pour une date donnée :
* les commandes déjà reçues ;
* les clients susceptibles de commander, avec leur probabilité et leur volume
  habituel ;
* le volume attendu par quartier.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, brier_score_loss, mean_absolute_error, roc_auc_score

from apps.logistics.models import Customer, Depot, Order

from . import registry

FEATURES = [
    "weekday", "horizon", "same_wd_rate", "last_same_wd", "rate_4w", "rate_13w",
    "days_since_last", "mean_gap", "tenure", "month_sin", "month_cos", "segment", "depot",
]
CATEGORICAL = ["segment", "depot"]
LABELS = {
    "weekday": "Jour de la semaine",
    "horizon": "Horizon de prévision",
    "same_wd_rate": "Habitude ce jour de la semaine (8 sem.)",
    "last_same_wd": "A commandé ce jour la semaine dernière",
    "rate_4w": "Rythme sur 4 semaines",
    "rate_13w": "Rythme sur 13 semaines",
    "days_since_last": "Jours depuis la dernière commande",
    "mean_gap": "Intervalle moyen entre commandes",
    "tenure": "Ancienneté du client",
    "month_sin": "Saison (sin)",
    "month_cos": "Saison (cos)",
    "segment": "Activité",
    "depot": "Dépôt",
}
TEST_DAYS = 28
TRAIN_DAYS = 150
MAX_HORIZON = 7


class History:
    """Matrice clients × jours des commandes passées, avec cumuls pour des calculs vectorisés."""

    def __init__(self, today: date):
        self.today = today
        customers = list(Customer.objects.values_list("id", "segment", "depot_id"))
        self.ids = np.array([c[0] for c in customers])
        self.segment = np.array([c[1] or "" for c in customers])
        self.depot = np.array([str(c[2]) for c in customers])
        self.index = {cid: i for i, cid in enumerate(self.ids)}

        first = Order.objects.filter(customer__isnull=False).order_by("delivery_date").values_list("delivery_date", flat=True).first()
        self.start = first or today
        self.days = (today - self.start).days  # jours d'historique (< today)
        self.O = np.zeros((len(self.ids), max(1, self.days)), dtype=np.int8)
        rows = (
            Order.objects.filter(customer__isnull=False, delivery_date__lt=today)
            .exclude(status=Order.Status.CANCELLED)
            .values_list("customer_id", "delivery_date")
        )
        for cid, d in rows:
            self.O[self.index[cid], (d - self.start).days] = 1

        C, D = self.O.shape
        self.cum = np.zeros((C, D + 1), dtype=np.int32)
        self.cum[:, 1:] = np.cumsum(self.O, axis=1)
        idx = np.where(self.O == 1, np.arange(D)[None, :], -1)
        self.last = np.maximum.accumulate(idx, axis=1)  # dernière commande ≤ d
        has = self.O.any(axis=1)
        self.first = np.where(has, self.O.argmax(axis=1), D + 1)

    def weekday_of(self, d: int) -> int:
        return (self.start + timedelta(days=int(d))).weekday()

    def features(self, target: int, asof: np.ndarray, rows: np.ndarray) -> pd.DataFrame:
        """Variables pour le jour cible `target` (indice), connues avant `asof` (indice exclu)."""
        C = len(rows)
        same, valid_count, last_same = np.zeros(C), np.zeros(C), np.full(C, np.nan)
        for k in range(1, 9):
            d = target - 7 * k
            ok = (d < asof) & (d >= 0) & (d < self.O.shape[1])
            values = np.where(ok, self.O[rows, np.clip(d, 0, self.O.shape[1] - 1)], 0)
            same += values
            valid_count += ok
            last_same = np.where(np.isnan(last_same) & ok, values, last_same)
        a = np.clip(asof, 0, self.O.shape[1])

        def window(n):
            lo = np.clip(a - n, 0, None)
            return (self.cum[rows, a] - self.cum[rows, lo]) / np.maximum(1, a - lo) * 7

        last = np.where(a > 0, self.last[rows, np.clip(a - 1, 0, None)], -1)
        days_since = np.where(last >= 0, a - 1 - last, 180).clip(0, 180)
        count_90 = self.cum[rows, a] - self.cum[rows, np.clip(a - 91, 0, None)]
        month = (self.start + timedelta(days=int(target))).month
        return pd.DataFrame({
            "weekday": self.weekday_of(target),
            "horizon": target - a + 1,
            "same_wd_rate": same / np.maximum(1, valid_count),
            "last_same_wd": last_same,
            "rate_4w": window(28),
            "rate_13w": window(91),
            "days_since_last": days_since,
            "mean_gap": np.where(count_90 > 0, 91 / np.maximum(count_90, 1), 120).clip(0, 120),
            "tenure": np.clip(a - self.first[rows], 0, 365),
            "month_sin": np.sin(2 * np.pi * month / 12),
            "month_cos": np.cos(2 * np.pi * month / 12),
            "segment": self.segment[rows],
            "depot": self.depot[rows],
        })


def _matrix(df, vocab):
    X = df[FEATURES].copy()
    for col in CATEGORICAL:
        X[col] = df[col].astype(str).map(vocab[col]).astype(float)
    return X.astype(float)


def _samples(h: History, targets, rng):
    frames, ys = [], []
    for t in targets:
        if h.weekday_of(t) == 6:
            continue
        horizon = rng.integers(1, MAX_HORIZON + 1, size=len(h.ids))
        asof = t - horizon + 1
        eligible = np.where(h.first < asof)[0]  # clients ayant déjà commandé
        if len(eligible) == 0:
            continue
        frame = h.features(t, asof[eligible], eligible)
        frame["day"] = t
        frames.append(frame)
        ys.append(h.O[eligible, t])
    return pd.concat(frames, ignore_index=True), np.concatenate(ys)


def train(today: date | None = None) -> dict:
    today = today or date.today()
    h = History(today)
    D = h.O.shape[1]
    if D < 120 or len(h.ids) == 0:
        return {"status": "historique insuffisant"}
    rng = np.random.default_rng(7)
    test_targets = range(D - TEST_DAYS, D)
    train_targets = range(max(91, D - TEST_DAYS - TRAIN_DAYS), D - TEST_DAYS)
    Xtr_raw, ytr = _samples(h, train_targets, rng)
    Xte_raw, yte = _samples(h, test_targets, rng)
    vocab = {col: {v: i for i, v in enumerate(sorted(set(Xtr_raw[col].astype(str)) | set(Xte_raw[col].astype(str))))}
             for col in CATEGORICAL}
    mask = [f in CATEGORICAL for f in FEATURES]
    params = dict(max_iter=250, learning_rate=0.06, max_leaf_nodes=31, min_samples_leaf=50,
                  l2_regularization=1.0, categorical_features=mask, random_state=7)
    model = HistGradientBoostingClassifier(**params).fit(_matrix(Xtr_raw, vocab), ytr)
    p = model.predict_proba(_matrix(Xte_raw, vocab))[:, 1]

    # Erreur sur le total journalier (ce qui compte pour dimensionner la flotte)
    by_day = pd.DataFrame({"day": Xte_raw["day"], "p": p, "y": yte}).groupby("day").sum()
    naive = np.array([h.O[:, d - 7].sum() for d in by_day.index])
    actual = by_day["y"].to_numpy()
    mae_total = mean_absolute_error(actual, by_day["p"])
    mae_naive = mean_absolute_error(actual, naive)

    bins = pd.qcut(p, 10, duplicates="drop")
    calib = pd.DataFrame({"p": p, "y": yte}).groupby(bins, observed=True).mean()
    metrics = {
        "auc": round(float(roc_auc_score(yte, p)), 3),
        "average_precision": round(float(average_precision_score(yte, p)), 3),
        "brier": round(float(brier_score_loss(yte, p)), 4),
        "base_rate": round(float(np.mean(yte)), 4),
        "daily_mae": round(float(mae_total), 2),
        "daily_mae_naive": round(float(mae_naive), 2),
        "daily_improvement_pct": round(float((1 - mae_total / mae_naive) * 100), 1) if mae_naive else None,
        "calibration": {"predicted": [round(float(v), 3) for v in calib["p"]],
                        "observed": [round(float(v), 3) for v in calib["y"]]},
        "daily": {
            "days": [(h.start + timedelta(days=int(d))).isoformat() for d in by_day.index],
            "actual": [int(v) for v in actual],
            "predicted": [round(float(v), 1) for v in by_day["p"]],
            "naive": [int(v) for v in naive],
        },
    }
    from sklearn.inspection import permutation_importance

    sample = _matrix(Xte_raw, vocab).sample(min(len(Xte_raw), 4000), random_state=7)
    perm = permutation_importance(model, sample, yte[sample.index], scoring="roc_auc", n_repeats=3, random_state=7)
    gains = np.clip(perm.importances_mean, 0, None)
    importances = [
        {"feature": LABELS[f], "importance": round(float(g / (gains.sum() or 1)) * 100, 1)}
        for f, g in sorted(zip(FEATURES, gains), key=lambda x: x[1], reverse=True)[:10]
    ]

    X_all = pd.concat([Xtr_raw, Xte_raw], ignore_index=True)
    final = HistGradientBoostingClassifier(**params).fit(_matrix(X_all, vocab), np.concatenate([ytr, yte]))
    registry.save(
        "propensity", "Commandes probables par client",
        {"model": final, "vocab": vocab},
        metrics, {"importances": importances}, len(Xtr_raw), len(Xte_raw),
    )
    return {k: v for k, v in metrics.items() if not isinstance(v, dict)}


# ---------------------------------------------------------------------------
# Prédiction
# ---------------------------------------------------------------------------

def predict(depot: Depot, target: date, today: date | None = None) -> dict | None:
    """Commandes attendues pour `depot` à la date `target` (1 à 7 jours à venir)."""
    artifact = registry.load("propensity")
    if artifact is None:
        return None
    today = today or date.today()
    horizon = max(1, min(MAX_HORIZON, (target - today).days))
    h = History(today)
    rows = np.where(h.depot == str(depot.pk))[0]
    t = h.O.shape[1] + (target - today).days  # indice du jour cible
    asof = np.full(len(rows), t - horizon + 1)
    asof = np.minimum(asof, h.O.shape[1])
    eligible = rows[h.first[rows] < asof]
    probabilities = {}
    if len(eligible) and target.weekday() != 6:
        frame = h.features(t, np.full(len(eligible), asof[0]), eligible)
        frame["horizon"] = horizon
        p = artifact["model"].predict_proba(_matrix(frame, artifact["vocab"]))[:, 1]
        probabilities = {int(h.ids[i]): float(pi) for i, pi in zip(eligible, p)}

    booked = set(
        Order.objects.filter(depot=depot, delivery_date=target, customer__isnull=False)
        .exclude(status=Order.Status.CANCELLED).values_list("customer_id", flat=True)
    )
    booked_count = Order.objects.filter(depot=depot, delivery_date=target).exclude(status=Order.Status.CANCELLED).count()
    return {"probabilities": probabilities, "booked": booked, "booked_count": booked_count, "horizon": horizon}
