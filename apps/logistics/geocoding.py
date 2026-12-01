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

SMALL_WORDS = {"de", "du", "des", "la", "le", "les", "et", "à", "au", "aux", "sur", "en", "sous"}


def pretty_street(name: str) -> str:
    """« Rue de bir-hakeim » → « Rue de Bir-Hakeim » (la Base Adresse Nationale laisse parfois des minuscules)."""
    words = []
    for i, word in enumerate(name.split(" ")):
        lower = word.lower()
        if i > 0 and lower in SMALL_WORDS:
            words.append(lower)
            continue
        parts = []
        for part in word.split("-"):
            if part.lower().startswith(("d'", "l'")) and len(part) > 2:
                parts.append(part[:2].lower() + part[2:3].upper() + part[3:])
            else:
                parts.append(part[:1].upper() + part[1:])
        words.append("-".join(parts))
    return " ".join(words)


def reverse_geocode_batch(points, timeout: int = 60) -> dict:
    """Adresses réelles les plus proches de points GPS, via l'API Adresse (un seul envoi CSV).

    `points` : itérable de (identifiant, latitude, longitude).
    Retourne {identifiant: {"address", "postal_code", "city", "distance_m"}} ; {} si le service échoue.
    """
    import csv
    import io
    import uuid

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "lat", "lon"])
    for identifier, lat, lon in points:
        writer.writerow([identifier, f"{lat:.6f}", f"{lon:.6f}"])

    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="data"; filename="points.csv"\r\n'
        "Content-Type: text/csv\r\n\r\n"
        f"{buffer.getvalue()}\r\n--{boundary}--\r\n"
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://api-adresse.data.gouv.fr/reverse/csv/",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "SmartDelivery/2.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8")
    except Exception:
        return {}

    results = {}
    for row in csv.DictReader(io.StringIO(text)):
        if row.get("result_status") != "ok" or not row.get("result_name"):
            continue
        try:
            distance = float(row.get("result_distance") or 0)
        except ValueError:
            distance = 0.0
        results[row["id"]] = {
            "address": pretty_street(row["result_name"]),
            "postal_code": row.get("result_postcode", ""),
            "city": row.get("result_city", ""),
            "distance_m": distance,
        }
    return results
