"""Modèles d'IA au niveau de l'arrêt, appris sur l'historique des livraisons.

* ``late``     – probabilité qu'une livraison soit en retard (> 15 min ou hors créneau) ;
* ``delay``    – retard attendu en minutes ;
* ``failure``  – probabilité d'échec (client absent, fermé, refus, accès) ;
* ``service``  – temps réellement passé sur place (utilisé par l'optimiseur).

Les variables décrivent ce qui est connu **avant** la tournée : heure prévue,
rang dans la tournée, distance depuis l'arrêt précédent, véhicule, quartier,
pluie prévue, créneau, colis, et l'historique du client calculé uniquement
sur ses livraisons **antérieures** (pas de fuite d'information).

Chaque prédiction de risque est accompagnée de ses raisons principales,
obtenues par occultation : on remplace une variable par sa valeur typique et
on mesure de combien la probabilité baisse.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, brier_score_loss, mean_absolute_error, roc_auc_score

from apps.logistics.models import DeliveryOutcome, Vehicle

from . import registry

NUMERIC = [
    "planned_hour", "stop_rank", "route_stops", "rank_ratio", "leg_km", "rain_mm", "weekday",
    "window_width", "slack_end", "service_planned", "weight_kg", "volume_m3", "priority",
    "cust_n", "cust_fail_rate", "cust_late_rate",
]
CATEGORICAL = ["vehicle_kind", "segment", "postal_code"]
FEATURES = NUMERIC + CATEGORICAL
LABELS = {
    "planned_hour": "Heure d'arrivée prévue",
    "stop_rank": "Rang dans la tournée",
    "route_stops": "Longueur de la tournée",
    "rank_ratio": "Position relative dans la tournée",
    "leg_km": "Distance depuis l'arrêt précédent",
    "rain_mm": "Pluie",
    "weekday": "Jour de la semaine",
    "window_width": "Largeur du créneau",
    "slack_end": "Marge avant la fin du créneau",
    "service_planned": "Temps de service déclaré",
    "weight_kg": "Poids du colis",
    "volume_m3": "Volume du colis",
    "priority": "Priorité",
    "cust_n": "Ancienneté du client (livraisons)",
    "cust_fail_rate": "Taux d'échec passé du client",
    "cust_late_rate": "Taux de retard passé du client",
    "vehicle_kind": "Type de véhicule",
    "segment": "Activité du client",
    "postal_code": "Quartier (code postal)",
}
PRIOR_FAIL = 0.067
PRIOR_LATE = 0.17
PRIOR_WEIGHT = 5
TEST_DAYS = 28
# Seuils d'alerte (≈ 2× le risque d'un arrêt typique d'une tournée optimisée)
LATE_ALERT = 0.08
FAILURE_ALERT = 0.10
KIND_LABELS = dict(Vehicle.Kind.choices)


# ---------------------------------------------------------------------------
# Construction des variables
# ---------------------------------------------------------------------------

def _minutes(series: pd.Series) -> pd.Series:
    return series.map(lambda t: t.hour * 60 + t.minute if t is not None and not pd.isna(t) else np.nan)


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    """Complète un DataFrame d'arrêts (colonnes brutes) avec les variables du modèle."""
    df = df.copy()
    planned = df["planned_min"].astype(float)
    tw_start = df["tw_start_min"].astype(float)
    tw_end = df["tw_end_min"].astype(float)
    df["planned_hour"] = planned / 60
    df["rank_ratio"] = df["stop_rank"] / df["route_stops"].clip(lower=1)
    df["window_width"] = np.where(tw_start.notna() & tw_end.notna(), tw_end - tw_start, 720)
    df["slack_end"] = np.where(tw_end.notna(), tw_end - planned, 600)
    df["cust_fail_rate"] = (df["cust_fails"] + PRIOR_FAIL * PRIOR_WEIGHT) / (df["cust_n"] + PRIOR_WEIGHT)
    df["cust_late_rate"] = (df["cust_lates"] + PRIOR_LATE * PRIOR_WEIGHT) / (df["cust_n"] + PRIOR_WEIGHT)
    return df


def history_frame() -> pd.DataFrame:
    """Une ligne par livraison passée, avec l'historique client antérieur à cette livraison."""
    rows = DeliveryOutcome.objects.select_related("order__customer").values_list(
        "order__delivery_date", "order__customer_id", "order__customer__segment", "order__delivery_postal_code",
        "planned_arrival", "order__time_window_start", "order__time_window_end", "order__service_time_minutes",
        "order__demand_kg", "order__volume_m3", "order__priority", "stop_rank", "route_stops", "leg_km",
        "vehicle_kind", "rain_mm", "is_late", "delay_minutes", "failed", "actual_service_minutes", "order_id",
    )
    df = pd.DataFrame.from_records(rows, columns=[
        "date", "customer_id", "segment", "postal_code", "planned", "tw_start", "tw_end", "service_planned",
        "weight_kg", "volume_m3", "priority", "stop_rank", "route_stops", "leg_km", "vehicle_kind", "rain_mm",
        "is_late", "delay", "failed", "service_actual", "order_id",
    ])
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    df["weekday"] = df["date"].dt.weekday
    df["planned_min"] = _minutes(df["planned"])
    df["tw_start_min"] = _minutes(df["tw_start"])
    df["tw_end_min"] = _minutes(df["tw_end"])
    for col in ("weight_kg", "volume_m3"):
        df[col] = df[col].astype(float)
    df["segment"] = df["segment"].fillna("")

    # Historique du client strictement antérieur (jour par jour, sans fuite)
    df = df.sort_values(["customer_id", "date", "order_id"]).reset_index(drop=True)
    daily = (
        df.groupby(["customer_id", "date"])
        .agg(n=("failed", "size"), fails=("failed", "sum"), lates=("is_late", "sum"))
        .groupby(level=0)
        .cumsum()
        .groupby(level=0)
        .shift(1, fill_value=0)
        .rename(columns={"n": "cust_n", "fails": "cust_fails", "lates": "cust_lates"})
    )
    df = df.join(daily, on=["customer_id", "date"])
    df[["cust_n", "cust_fails", "cust_lates"]] = df[["cust_n", "cust_fails", "cust_lates"]].fillna(0)
    return add_derived(df).sort_values("date").reset_index(drop=True)


def customer_history(customer_ids, before) -> dict:
    """Statistiques passées (n, échecs, retards) de chaque client avant la date `before`."""
    from django.db.models import Count, Q

    rows = (
        DeliveryOutcome.objects.filter(order__customer_id__in=list(customer_ids), order__delivery_date__lt=before)
        .values("order__customer_id")
        .annotate(n=Count("id"), fails=Count("id", filter=Q(failed=True)), lates=Count("id", filter=Q(is_late=True)))
    )
    return {r["order__customer_id"]: (r["n"], r["fails"], r["lates"]) for r in rows}


# ---------------------------------------------------------------------------
# Encodage des catégories (HistGradientBoosting accepte des codes entiers)
# ---------------------------------------------------------------------------

def _fit_vocab(df):
    return {col: {v: i for i, v in enumerate(sorted(df[col].astype(str).unique()))} for col in CATEGORICAL}


def _matrix(df: pd.DataFrame, vocab: dict) -> pd.DataFrame:
    X = df[FEATURES].copy()
    for col in CATEGORICAL:
        X[col] = df[col].astype(str).map(vocab[col]).astype(float)  # inconnu → NaN (traité comme manquant)
    return X.astype(float)


def _cat_mask():
    return [f in CATEGORICAL for f in FEATURES]


# ---------------------------------------------------------------------------
# Entraînement
# ---------------------------------------------------------------------------

def _split(df):
    cutoff = df["date"].max() - pd.Timedelta(days=TEST_DAYS)
    return df[df["date"] <= cutoff], df[df["date"] > cutoff]


def _importances(model, X, y, scoring):
    sample = X.sample(min(len(X), 3000), random_state=7)
    result = permutation_importance(model, sample, y.loc[sample.index], scoring=scoring, n_repeats=3, random_state=7)
    gains = np.clip(result.importances_mean, 0, None)
    total = gains.sum() or 1.0
    ranked = sorted(zip(FEATURES, gains), key=lambda x: x[1], reverse=True)
    return [{"feature": LABELS[f], "importance": round(float(g / total) * 100, 1)} for f, g in ranked[:10]]


def _classifier_metrics(y, p):
    order = np.argsort(-p)
    top = order[: max(1, len(p) // 10)]
    bins = pd.qcut(p, 10, duplicates="drop")
    calib = pd.DataFrame({"p": p, "y": y}).groupby(bins, observed=True).mean()
    return {
        "auc": round(float(roc_auc_score(y, p)), 3),
        "average_precision": round(float(average_precision_score(y, p)), 3),
        "brier": round(float(brier_score_loss(y, p)), 4),
        "base_rate": round(float(np.mean(y)), 4),
        "top10_capture": round(float(np.asarray(y)[top].sum() / max(1, np.sum(y))), 3),
        "calibration": {"predicted": [round(float(v), 3) for v in calib["p"]],
                        "observed": [round(float(v), 3) for v in calib["y"]]},
    }


def _reference(X: pd.DataFrame) -> dict:
    ref = {}
    for col in FEATURES:
        series = X[col].dropna()
        ref[col] = float(series.mode().iloc[0]) if col in CATEGORICAL else float(series.median())
    return ref


def train_classifier(df, target, name, title):
    train, test = _split(df)
    vocab = _fit_vocab(df)
    Xtr, Xte = _matrix(train, vocab), _matrix(test, vocab)
    ytr, yte = train[target].astype(int), test[target].astype(int)
    model = HistGradientBoostingClassifier(
        max_iter=250, learning_rate=0.06, max_leaf_nodes=31, min_samples_leaf=40,
        l2_regularization=1.0, categorical_features=_cat_mask(), random_state=7,
    ).fit(Xtr, ytr)
    p = model.predict_proba(Xte)[:, 1]
    metrics = _classifier_metrics(yte.to_numpy(), p)
    importances = _importances(model, Xte, yte, "roc_auc")

    final = HistGradientBoostingClassifier(**model.get_params()).fit(_matrix(df, vocab), df[target].astype(int))
    artifact = {"model": final, "vocab": vocab, "reference": _reference(_matrix(df, vocab)), "kind": "classifier"}
    registry.save(name, title, artifact, metrics, {"importances": importances, "target": target}, len(train), len(test))
    return metrics


def train_regressor(df, target, name, title, baseline_col=None, clip=None):
    data = df.copy()
    if clip:
        data[target] = data[target].clip(*clip)
    train, test = _split(data)
    vocab = _fit_vocab(data)
    Xtr, Xte = _matrix(train, vocab), _matrix(test, vocab)
    model = HistGradientBoostingRegressor(
        loss="absolute_error", max_iter=250, learning_rate=0.06, max_leaf_nodes=31, min_samples_leaf=40,
        l2_regularization=1.0, categorical_features=_cat_mask(), random_state=7,
    ).fit(Xtr, train[target])
    pred = model.predict(Xte)
    baseline = test[baseline_col].to_numpy() if baseline_col else np.full(len(test), float(np.median(train[target])))
    mae, mae_base = mean_absolute_error(test[target], pred), mean_absolute_error(test[target], baseline)
    metrics = {
        "mae": round(float(mae), 2),
        "mae_baseline": round(float(mae_base), 2),
        "improvement_pct": round(float((1 - mae / mae_base) * 100), 1) if mae_base else None,
        "baseline": "valeur déclarée" if baseline_col else "médiane historique",
    }
    importances = _importances(model, Xte, test[target], "neg_mean_absolute_error")
    final = HistGradientBoostingRegressor(**model.get_params()).fit(_matrix(data, vocab), data[target])
    artifact = {"model": final, "vocab": vocab, "reference": _reference(_matrix(data, vocab)), "kind": "regressor"}
    registry.save(name, title, artifact, metrics, {"importances": importances, "target": target}, len(train), len(test))
    return metrics


def train_all_stop_models() -> dict:
    df = history_frame()
    if len(df) < 500:
        return {"stop_models": "historique insuffisant (< 500 livraisons)"}
    results = {
        "late": train_classifier(df, "is_late", "late", "Retards de livraison"),
        "delay": train_regressor(df, "delay", "delay", "Retard attendu (minutes)", clip=(-30, 120)),
        "failure": train_classifier(df, "failed", "failure", "Échecs de livraison"),
    }
    served = df[~df["failed"]]
    results["service"] = train_regressor(
        served, "service_actual", "service", "Temps de service sur place", baseline_col="service_planned"
    )
    return results


# ---------------------------------------------------------------------------
# Prédiction et explications
# ---------------------------------------------------------------------------

def _fmt_time(hours: float) -> str:
    minutes = int(round(hours * 60))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _reason_text(feature: str, row: pd.Series, kind: str = "late") -> str:
    v = row.get(feature)
    if feature == "planned_hour":
        rush = 7.5 <= v < 9.5 or 16.5 <= v < 19
        return f"Arrivée vers {_fmt_time(v)}" + (" (heure de pointe)" if rush else "")
    if feature in ("stop_rank", "rank_ratio", "route_stops"):
        return f"Arrêt n° {int(row['stop_rank'])} sur {int(row['route_stops'])} : les aléas s'accumulent"
    if feature == "leg_km":
        return f"Trajet de {v:.1f} km depuis l'arrêt précédent".replace(".", ",")
    if feature == "rain_mm":
        return f"Pluie prévue ({v:.0f} mm)" if v >= 1 else "Temps sec"
    if feature == "postal_code":
        return f"Quartier {v} (circulation dense)" if kind == "late" else f"Quartier {v} (échecs plus fréquents)"
    if feature == "vehicle_kind":
        return f"Véhicule : {KIND_LABELS.get(v, v)}"
    if feature in ("slack_end", "window_width"):
        if row["slack_end"] < 600:
            return f"Créneau serré : {int(max(0, row['slack_end']))} min de marge"
        return "Pas de créneau imposé"
    if feature == "cust_fail_rate":
        return f"Client : {int(row['cust_fails'])} échec(s) sur {int(row['cust_n'])} livraisons"
    if feature == "cust_late_rate":
        return f"Client souvent livré en retard ({int(row['cust_lates'])}/{int(row['cust_n'])})"
    if feature == "cust_n":
        return "Nouveau client, peu d'historique" if row["cust_n"] < 3 else f"{int(row['cust_n'])} livraisons passées"
    if feature == "segment":
        return f"Type de client : {v}"
    if feature == "weekday":
        return ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"][int(v)] + " : journée chargée"
    if feature == "weight_kg":
        return f"Colis lourd ({v:.0f} kg)"
    if feature == "volume_m3":
        return f"Colis volumineux ({v:.1f} m³)".replace(".", ",")
    if feature == "service_planned":
        return f"Temps de service déclaré : {v:.0f} min"
    if feature == "priority":
        return "Commande prioritaire" if v > 1 else "Priorité normale"
    return LABELS.get(feature, feature)


def _explain(artifact, X: pd.DataFrame, raw: pd.DataFrame, base: np.ndarray, kind: str, top: int = 3) -> list[list[dict]]:
    """Raisons principales par occultation (variable remplacée par sa valeur typique)."""
    model, ref = artifact["model"], artifact["reference"]
    groups = [f for f in FEATURES if f not in ("rank_ratio", "route_stops", "window_width", "cust_late_rate")]
    linked = {"stop_rank": ["rank_ratio", "route_stops"], "slack_end": ["window_width"], "cust_fail_rate": ["cust_late_rate"]}
    blocks = []
    for feature in groups:
        Xm = X.copy()
        for col in [feature] + linked.get(feature, []):
            Xm[col] = ref[col]
        blocks.append(Xm)
    stacked = pd.concat(blocks, ignore_index=True)
    probs = model.predict_proba(stacked)[:, 1].reshape(len(groups), len(X))
    contributions = base[None, :] - probs  # > 0 : la variable augmente le risque

    reasons = []
    for i in range(len(X)):
        order = np.argsort(-contributions[:, i])
        texts = []
        for j in order[:top]:
            if contributions[j, i] < max(0.01, 0.15 * base[i]):
                break
            texts.append({"text": _reason_text(groups[j], raw.iloc[i], kind), "impact": round(float(contributions[j, i]) * 100)})
        reasons.append(texts)
    return reasons


def predict_stops(raw: pd.DataFrame, explain: bool = True) -> pd.DataFrame | None:
    """Prédit retard, minutes de retard, échec et temps de service pour des arrêts planifiés.

    `raw` contient les colonnes brutes : planned_min, tw_start_min, tw_end_min,
    stop_rank, route_stops, leg_km, rain_mm, weekday, service_planned, weight_kg,
    volume_m3, priority, cust_n, cust_fails, cust_lates, vehicle_kind, segment, postal_code.
    """
    artifacts = {name: registry.load(name) for name in ("late", "delay", "failure", "service")}
    if not all(artifacts.values()) or raw.empty:
        return None
    df = add_derived(raw)
    out = pd.DataFrame(index=df.index)

    X = _matrix(df, artifacts["late"]["vocab"])
    out["p_late"] = artifacts["late"]["model"].predict_proba(X)[:, 1]
    out["delay"] = artifacts["delay"]["model"].predict(_matrix(df, artifacts["delay"]["vocab"]))
    Xf = _matrix(df, artifacts["failure"]["vocab"])
    out["p_fail"] = artifacts["failure"]["model"].predict_proba(Xf)[:, 1]
    out["service"] = np.clip(artifacts["service"]["model"].predict(_matrix(df, artifacts["service"]["vocab"])), 2, 120)

    if explain:
        late_reasons = _explain(artifacts["late"], X, df, out["p_late"].to_numpy(), "late")
        fail_reasons = _explain(artifacts["failure"], Xf, df, out["p_fail"].to_numpy(), "failure")
        out["reasons"] = [
            ([{"kind": "late", **r} for r in lr] if p_l >= LATE_ALERT else [])
            + ([{"kind": "failure", **r} for r in fr] if p_f >= FAILURE_ALERT else [])
            for lr, fr, p_l, p_f in zip(late_reasons, fail_reasons, out["p_late"], out["p_fail"])
        ]
    return out
