import json
import urllib.parse
import urllib.request


def get_osrm_matrix(locations):
    """
    locations = [(lat, lon), (lat, lon), ...]

    Retourne :
    - distance_matrix_m : distances routières en mètres
    - duration_matrix_s : durées routières en secondes

    Si OSRM échoue, retourne None, None.
    """

    if not locations:
        return None, None

    coordinates = ";".join(
        f"{lon},{lat}" for lat, lon in locations
    )

    params = urllib.parse.urlencode(
        {
            "annotations": "distance,duration",
        }
    )

    url = f"https://router.project-osrm.org/table/v1/driving/{coordinates}?{params}"

    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))

        if data.get("code") != "Ok":
            return None, None

        distance_matrix_m = data.get("distances")
        duration_matrix_s = data.get("durations")

        return distance_matrix_m, duration_matrix_s

    except Exception:
        return None, None