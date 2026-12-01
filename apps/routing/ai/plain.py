"""Traduction des modèles et de leurs scores en langage courant, pour tous les utilisateurs."""

from __future__ import annotations

MODEL_GUIDE = {
    "late": {
        "question": "Va-t-on arriver en retard ?",
        "icon": "clock", "tone": "amber",
        "what": "Pour chaque arrêt d'une tournée, l'IA estime la chance d'arriver avec plus de 15 minutes de retard, ou après la fin du créneau du client.",
        "example": "Arrêt n° 17, arrivée prévue à 17 h 40 en heure de pointe : risque élevé.",
        "action": "Prévenir le client d'un possible décalage, ou avancer l'arrêt dans la tournée.",
        "where": ("routing:optimization_job_list", "Voir dans les tournées"),
    },
    "delay": {
        "question": "De combien de minutes ?",
        "icon": "clock", "tone": "amber",
        "what": "L'IA estime le retard probable, en minutes, de chaque arrêt planifié.",
        "example": "Arrivée prévue 10 h 15, retard probable de 8 minutes.",
        "action": "Annoncer au client une heure d'arrivée réaliste.",
        "where": ("routing:optimization_job_list", "Voir dans les tournées"),
    },
    "failure": {
        "question": "Le client sera-t-il là ?",
        "icon": "alert", "tone": "red",
        "what": "L'IA estime la chance qu'une livraison échoue : client absent, magasin fermé, colis refusé ou accès impossible.",
        "example": "Ce salon a été absent 12 fois sur 40 et le passage est prévu à l'heure du déjeuner : risque élevé.",
        "action": "Appeler ou envoyer un SMS la veille pour éviter un second passage.",
        "where": ("routing:optimization_job_list", "Voir dans les tournées"),
    },
    "service": {
        "question": "Combien de temps chez chaque client ?",
        "icon": "gauge", "tone": "teal",
        "what": "Le temps saisi à la commande est souvent trop optimiste. L'IA estime le temps réellement passé sur place.",
        "example": "Temps saisi : 10 min ; temps prévu par l'IA : 16 min (colis lourd, restaurant).",
        "action": "Rien à faire : cochez « Optimiser avec l'IA » et les horaires des tournées tiennent compte de ces temps.",
        "where": ("routing:optimization_job_create", "Lancer une optimisation"),
    },
    "propensity": {
        "question": "Qui va commander cette semaine ?",
        "icon": "calendar", "tone": "",
        "what": "D'après les habitudes de chaque client, l'IA estime qui va probablement commander dans les 7 prochains jours.",
        "example": "La boulangerie Martin commande presque tous les mardis : commande très probable mardi.",
        "action": "Prévoir assez de véhicules et de personnel à l'avance, quartier par quartier.",
        "where": ("routing:anticipation", "Voir les commandes probables"),
    },
}


def _stars_from_auc(auc: float) -> tuple[int, str]:
    for threshold, stars, label in ((0.85, 5, "Excellente"), (0.75, 4, "Très bonne"), (0.65, 3, "Bonne"),
                                    (0.55, 2, "Correcte")):
        if auc >= threshold:
            return stars, label
    return 1, "Faible"


def _stars_from_gain(gain_pct: float) -> tuple[int, str]:
    for threshold, stars, label in ((30, 5, "Excellente"), (20, 4, "Très bonne"), (10, 3, "Bonne"), (0, 2, "Correcte")):
        if gain_pct > threshold:
            return stars, label
    return 1, "Faible"


def _num(value, digits=1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def verdict(name: str, metrics: dict) -> dict:
    """Note de fiabilité (étoiles) + une phrase compréhensible par tous."""
    if name in ("late", "failure"):
        stars, label = _stars_from_auc(metrics["auc"])
        capture = metrics["top10_capture"] * 100
        what = "retards" if name == "late" else "échecs de livraison"
        sentence = (
            f"En ne surveillant que <strong>1 livraison sur 10</strong> (celles que l'IA juge les plus risquées), "
            f"on repère <strong>{capture:.0f} % de tous les {what}</strong>, soit {_num(capture / 10)} fois mieux "
            f"qu'en choisissant au hasard."
        )
    elif name in ("delay", "service"):
        stars, label = _stars_from_gain(metrics.get("improvement_pct") or 0)
        if name == "delay":
            sentence = (
                f"Ses estimations de retard se trompent en moyenne de <strong>{_num(metrics['mae'])} minutes</strong>, "
                f"contre {_num(metrics['mae_baseline'])} minutes sans l'IA."
            )
        else:
            sentence = (
                f"Elle estime le temps passé chez un client à <strong>{_num(metrics['mae'])} minutes près</strong>, "
                f"contre {_num(metrics['mae_baseline'])} minutes d'écart avec le temps saisi à la main."
            )
    elif name == "propensity":
        stars, label = _stars_from_auc(metrics["auc"])
        sentence = (
            f"Elle annonce le nombre de commandes du jour à <strong>± {_num(metrics['daily_mae'])} près</strong> en moyenne, "
            f"contre ± {_num(metrics['daily_mae_naive'])} avec la méthode « comme la semaine dernière »."
        )
    else:
        return {"stars": 0, "label": "—", "sentence": ""}
    return {"stars": stars, "label": label, "sentence": sentence}


def demand_verdict(mape: float | None) -> dict | None:
    """Note de la prévision de volume à partir de son erreur relative moyenne (MAPE)."""
    if mape is None:
        return None
    for threshold, stars, label in ((10, 5, "Excellente"), (15, 4, "Très bonne"), (20, 3, "Bonne"), (30, 2, "Correcte")):
        if mape <= threshold:
            return {"stars": stars, "label": label}
    return {"stars": 1, "label": "Faible"}
