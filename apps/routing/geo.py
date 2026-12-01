"""Distances, temps de trajet et géométries routières.

Source principale : OSRM (réseau routier OpenStreetMap). En cas d'indisponibilité
(pas de réseau, trop de points, serveur saturé) on retombe sur une estimation
« vol d'oiseau × facteur de détour », documentée dans `matrix_source`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import urllib.parse
import urllib.request
from dataclasses import dataclass
from math import atan2, cos, radians, sin, sqrt

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

OSRM_MAX_COORDINATES = 100
USER_AGENT = "SmartDelivery/2.0 (route optimisation demo)"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return radius * 2 * atan2(sqrt(a), sqrt(1 - a))


@dataclass
class TravelMatrix:
    distance_m: list[list[int]]
    duration_s: list[list[int]]
    source: str  # "osrm" | "estimation"


def _cache_key(prefix: str, locations) -> str:
    raw = json.dumps([[round(lat, 5), round(lon, 5)] for lat, lon in locations])
    return f"{prefix}:{hashlib.sha1(raw.encode()).hexdigest()}"


def _http_json(url: str, timeout: int):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def estimated_matrix(locations) -> TravelMatrix:
    cfg = settings.ROUTING
    detour = cfg["DETOUR_FACTOR"]
    speed_ms = cfg["FALLBACK_SPEED_KMH"] / 3.6
    n = len(locations)
    distance = [[0] * n for _ in range(n)]
    duration = [[0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            meters = haversine_km(*locations[i], *locations[j]) * 1000 * detour
            seconds = meters / speed_ms
            distance[i][j] = distance[j][i] = int(round(meters))
            duration[i][j] = duration[j][i] = int(round(seconds))
    return TravelMatrix(distance, duration, "estimation")


def osrm_matrix(locations) -> TravelMatrix | None:
    cfg = settings.ROUTING
    if not cfg["USE_OSRM"] or len(locations) > OSRM_MAX_COORDINATES or len(locations) < 2:
        return None

    key = _cache_key("osrm-table", locations)
    cached = cache.get(key)
    if cached:
        return TravelMatrix(**cached)

    coordinates = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in locations)
    params = urllib.parse.urlencode({"annotations": "distance,duration"})
    url = f"{cfg['OSRM_URL']}/table/v1/driving/{coordinates}?{params}"

    try:
        data = _http_json(url, cfg["OSRM_TIMEOUT"])
    except Exception as error:  # réseau, timeout, JSON invalide…
        logger.warning("OSRM table indisponible : %s", error)
        return None

    if data.get("code") != "Ok":
        logger.warning("OSRM table a répondu %s", data.get("code"))
        return None

    fallback = estimated_matrix(locations)

    def clean(matrix, backup):
        # OSRM renvoie null pour les paires non routables : on complète par l'estimation.
        return [
            [int(round(value)) if value is not None else backup[i][j] for j, value in enumerate(row)]
            for i, row in enumerate(matrix)
        ]

    result = TravelMatrix(
        distance_m=clean(data["distances"], fallback.distance_m),
        duration_s=clean(data["durations"], fallback.duration_s),
        source="osrm",
    )
    cache.set(key, result.__dict__, 60 * 60 * 24)
    return result


def travel_matrix(locations) -> TravelMatrix:
    """Matrice distances/temps pour `locations` = [(lat, lon), ...]."""
    return osrm_matrix(locations) or estimated_matrix(locations)


def route_geometry(waypoints) -> list[list[float]]:
    """Tracé routier [[lat, lon], ...] passant par `waypoints` (dépôt → arrêts → dépôt).

    Retourne la ligne brisée entre les waypoints si OSRM est indisponible.
    """
    straight = [[round(lat, 6), round(lon, 6)] for lat, lon in waypoints]
    cfg = settings.ROUTING
    if not cfg["USE_OSRM"] or len(waypoints) < 2 or len(waypoints) > OSRM_MAX_COORDINATES:
        return straight

    key = _cache_key("osrm-route", waypoints)
    cached = cache.get(key)
    if cached:
        return cached

    coordinates = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints)
    params = urllib.parse.urlencode({"overview": "full", "geometries": "geojson"})
    url = f"{cfg['OSRM_URL']}/route/v1/driving/{coordinates}?{params}"

    try:
        data = _http_json(url, cfg["OSRM_TIMEOUT"])
        points = data["routes"][0]["geometry"]["coordinates"]
    except Exception as error:
        logger.warning("OSRM route indisponible : %s", error)
        return straight

    # Allège le tracé pour garder des pages rapides (≈ 1 500 points max).
    step = max(1, len(points) // 1500)
    geometry = [[round(lat, 5), round(lon, 5)] for lon, lat in points[::step]]
    if points and geometry[-1] != [round(points[-1][1], 5), round(points[-1][0], 5)]:
        geometry.append([round(points[-1][1], 5), round(points[-1][0], 5)])
    cache.set(key, geometry, 60 * 60 * 24)
    return geometry
