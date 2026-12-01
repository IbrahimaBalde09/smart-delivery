"""Guidage routier pas à pas pour les chauffeurs (feuille de route).

À partir des points d'une tournée (dépôt → livraisons → dépôt), on demande à
OSRM l'itinéraire détaillé de chaque trajet (« leg ») et on traduit ses
manœuvres en consignes françaises : « Tourner à droite sur Quai d'Ivry »,
« Au rond-point, prendre la 2ᵉ sortie »…

Si OSRM est indisponible, la feuille de route reste utilisable : carte avec les
lignes du tracé enregistré et liens de navigation GPS (Google Maps, Waze).
"""

from __future__ import annotations

import logging
import urllib.parse

from django.conf import settings
from django.core.cache import cache

from .geo import OSRM_MAX_COORDINATES, _cache_key, _http_json

logger = logging.getLogger(__name__)

MODIFIERS = {
    "uturn": "faire demi-tour",
    "sharp right": "franchement à droite",
    "right": "à droite",
    "slight right": "légèrement à droite",
    "straight": "tout droit",
    "slight left": "légèrement à gauche",
    "left": "à gauche",
    "sharp left": "franchement à gauche",
}


def _road(step: dict) -> str:
    name = (step.get("name") or "").strip()
    ref = (step.get("ref") or "").strip()
    if name and ref:
        return f"{name} ({ref})"
    return name or ref


def _on(road: str) -> str:
    return f" sur {road}" if road else ""


def _towards(step: dict) -> str:
    destinations = (step.get("destinations") or "").strip()
    return f" en direction de {destinations}" if destinations else ""


def instruction(step: dict) -> str:
    """Consigne en français pour une manœuvre OSRM."""
    maneuver = step.get("maneuver", {})
    kind = maneuver.get("type", "")
    modifier = maneuver.get("modifier", "")
    turn = MODIFIERS.get(modifier, "")
    road = _road(step)

    if kind == "depart":
        return f"Partir{_on(road)}" if road else "Partir"
    if kind == "arrive":
        side = {"right": " (à droite)", "left": " (à gauche)"}.get(modifier, "")
        return f"Arrivée à destination{side}"
    if kind in ("roundabout", "rotary", "exit roundabout", "exit rotary"):
        exit_number = maneuver.get("exit")
        if exit_number:
            ordinal = "1ʳᵉ" if exit_number == 1 else f"{exit_number}ᵉ"
            return f"Au rond-point, prendre la {ordinal} sortie{_on(road)}"
        return f"Au rond-point, continuer{_on(road)}"
    if kind == "roundabout turn":
        return f"Au rond-point, tourner {turn}{_on(road)}".strip()
    if modifier == "uturn":
        return f"Faire demi-tour{_on(road)}"
    if kind == "turn":
        return f"Tourner {turn}{_on(road)}" if turn != "tout droit" else f"Continuer tout droit{_on(road)}"
    if kind in ("new name", "continue"):
        if turn in ("", "tout droit"):
            return f"Continuer{_on(road)}"
        return f"Continuer {turn}{_on(road)}"
    if kind == "merge":
        return f"S'insérer{_on(road)}"
    if kind == "on ramp":
        return f"Prendre la bretelle {turn}{_towards(step)}".replace("  ", " ").strip()
    if kind == "off ramp":
        return f"Prendre la sortie {turn}{_towards(step) or _on(road)}".replace("  ", " ").strip()
    if kind == "fork":
        return f"À l'embranchement, rester {turn}{_on(road)}"
    if kind == "end of road":
        return f"Au bout de la route, tourner {turn}{_on(road)}"
    return f"Continuer{_on(road)}"


def _format_distance(meters: float) -> str:
    if meters >= 1000:
        return f"{meters / 1000:.1f} km".replace(".", ",")
    return f"{int(round(meters / 10) * 10)} m"


def turn_by_turn(waypoints) -> list[dict] | None:
    """Itinéraire détaillé entre des points [(lat, lon), …].

    Retourne une liste de trajets (un par paire de points consécutifs) :
    ``{"distance_m", "duration_s", "geometry": [[lat, lon]…], "steps": [{"text", "distance"}]}``.
    """
    cfg = settings.ROUTING
    if not cfg["USE_OSRM"] or len(waypoints) < 2 or len(waypoints) > OSRM_MAX_COORDINATES:
        return None
    key = _cache_key("osrm-steps", waypoints)
    cached = cache.get(key)
    if cached is not None:
        return cached

    coordinates = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints)
    params = urllib.parse.urlencode({"overview": "false", "steps": "true", "geometries": "geojson"})
    try:
        data = _http_json(f"{cfg['OSRM_URL']}/route/v1/driving/{coordinates}?{params}", cfg["OSRM_TIMEOUT"])
        legs = data["routes"][0]["legs"]
    except Exception as error:
        logger.warning("Guidage OSRM indisponible : %s", error)
        return None

    result = []
    for leg in legs:
        geometry, steps = [], []
        for step in leg["steps"]:
            points = step.get("geometry", {}).get("coordinates", [])
            geometry.extend([[round(lat, 5), round(lon, 5)] for lon, lat in points])
            if step["maneuver"]["type"] == "arrive":
                continue
            text = instruction(step)
            # On fusionne les « continuer sur la même rue » successifs.
            if steps and text == steps[-1]["text"]:
                steps[-1]["meters"] += step["distance"]
                steps[-1]["distance"] = _format_distance(steps[-1]["meters"])
                continue
            steps.append({"text": text, "meters": step["distance"], "distance": _format_distance(step["distance"])})
        step_every = max(1, len(geometry) // 600)
        result.append({
            "distance_m": leg["distance"],
            "duration_s": leg["duration"],
            "geometry": geometry[::step_every] + ([geometry[-1]] if geometry else []),
            "steps": steps,
        })
    cache.set(key, result, 60 * 60 * 24)
    return result


# ---------------------------------------------------------------------------
# Liens vers les applications de navigation du téléphone
# ---------------------------------------------------------------------------

def google_maps_url(origin, destination, waypoints=()) -> str:
    params = {
        "api": "1",
        "origin": f"{origin[0]:.6f},{origin[1]:.6f}",
        "destination": f"{destination[0]:.6f},{destination[1]:.6f}",
        "travelmode": "driving",
    }
    if waypoints:
        params["waypoints"] = "|".join(f"{lat:.6f},{lon:.6f}" for lat, lon in waypoints)
    return "https://www.google.com/maps/dir/?" + urllib.parse.urlencode(params)


def waze_url(destination) -> str:
    return f"https://waze.com/ul?ll={destination[0]:.6f},{destination[1]:.6f}&navigate=yes"


def google_maps_segments(points, size: int = 10) -> list[dict]:
    """Découpe la tournée en liens Google Maps (10 points max par lien : départ + 8 étapes + arrivée)."""
    segments = []
    start = 0
    while start < len(points) - 1:
        end = min(start + size - 1, len(points) - 1)
        chunk = points[start:end + 1]
        segments.append({
            "from": start,
            "to": end,
            "url": google_maps_url(chunk[0], chunk[-1], chunk[1:-1]),
        })
        start = end
    return segments
