"""Pluie prévue par dépôt : prévisions Open-Meteo (gratuites, sans clé) avec repli.

La pluie est une variable des modèles de retard et d'échec. Pour les jours à
venir, on interroge Open-Meteo une fois toutes les 3 heures par dépôt ; si le
service est injoignable, on garde la valeur déjà connue (ou 0).
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from datetime import date

from django.conf import settings
from django.core.cache import cache

from apps.logistics.models import DailyWeather, Depot

logger = logging.getLogger(__name__)
URL = "https://api.open-meteo.com/v1/forecast"


def refresh_forecast(depot: Depot) -> bool:
    key = f"weather-refresh:{depot.pk}"
    if not settings.WEATHER_ENABLED or cache.get(key) or not depot.is_geocoded:
        return False
    cache.set(key, True, 3 * 3600)
    params = urllib.parse.urlencode({
        "latitude": f"{float(depot.latitude):.3f}",
        "longitude": f"{float(depot.longitude):.3f}",
        "daily": "precipitation_sum",
        "timezone": "Europe/Paris",
        "forecast_days": 8,
    })
    try:
        request = urllib.request.Request(f"{URL}?{params}", headers={"User-Agent": "SmartDelivery/2.0"})
        with urllib.request.urlopen(request, timeout=6) as response:
            data = json.loads(response.read().decode("utf-8"))
        days, rain = data["daily"]["time"], data["daily"]["precipitation_sum"]
    except Exception as error:
        logger.info("Open-Meteo indisponible (%s) : on garde les valeurs connues.", error)
        return False
    for day, mm in zip(days, rain):
        DailyWeather.objects.update_or_create(
            depot=depot, date=date.fromisoformat(day),
            defaults={"rain_mm": float(mm or 0), "source": "open-meteo"},
        )
    return True


def rain_for(depot: Depot, day: date) -> tuple[float, str]:
    """(pluie en mm, source) pour un dépôt et une date."""
    if day >= date.today():
        refresh_forecast(depot)
    row = DailyWeather.objects.filter(depot=depot, date=day).first()
    if row is None:
        return 0.0, "inconnue"
    return float(row.rain_mm), row.source
