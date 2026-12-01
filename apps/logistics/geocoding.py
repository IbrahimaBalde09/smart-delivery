import json
import urllib.parse
import urllib.request
from decimal import Decimal


def geocode_address(address: str, postal_code: str, city: str, country: str = "France"):
    """
    Géocode une adresse française avec l'API Adresse.
    Retourne (latitude, longitude) ou (None, None).
    """

    query = f"{address}, {postal_code} {city}, {country}"

    params = urllib.parse.urlencode(
        {
            "q": query,
            "limit": 1,
        }
    )

    url = f"https://api-adresse.data.gouv.fr/search/?{params}"

    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))

        features = data.get("features", [])

        if not features:
            return None, None

        coordinates = features[0]["geometry"]["coordinates"]

        longitude = Decimal(str(coordinates[0]))
        latitude = Decimal(str(coordinates[1]))

        return latitude, longitude

    except Exception:
        return None, None