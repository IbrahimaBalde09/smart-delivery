"""ETA probabilistes : simulation Monte-Carlo des tournées.

Le plan du solveur repose sur des temps de trajet « moyens » sans trafic.
Sur le terrain, les durées varient : congestion aux heures de pointe, aléas
journaliers (météo, travaux) et durées de service irrégulières. On simule
chaque tournée plusieurs centaines de fois pour estimer :

* la probabilité d'arriver dans le créneau de chaque client ;
* l'heure d'arrivée au 90ᵉ percentile (P90) ;
* l'heure de retour au dépôt au P90 (risque d'heures supplémentaires).

Modèle de bruit
---------------
* facteur journalier commun à toute la tournée : log-normal (σ = 0,10) ;
* facteur par tronçon : log-normal (σ = 0,22), moyenne 1 ;
* congestion : ×1,30 entre 7 h 30–9 h 30 et 16 h 30–19 h ;
* service sur place : loi Gamma (k = 4), moyenne = temps prévu.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

RUSH_HOURS = ((7.5 * 3600, 9.5 * 3600), (16.5 * 3600, 19 * 3600))
RUSH_FACTOR = 1.30
DAY_SIGMA = 0.10
LEG_SIGMA = 0.22
SERVICE_SHAPE = 4.0


@dataclass
class LegInput:
    travel_s: int
    service_s: int
    tw_start_s: int | None
    tw_end_s: int | None


@dataclass
class RouteRisk:
    on_time_probability: list[float]
    arrival_p50_s: list[int]
    arrival_p90_s: list[int]
    return_p50_s: int
    return_p90_s: int

    @property
    def on_time_rate(self) -> float:
        if not self.on_time_probability:
            return 1.0
        return float(np.mean(self.on_time_probability))


def _lognormal(rng, sigma, size):
    # Moyenne 1 : mu = -σ²/2
    return rng.lognormal(mean=-(sigma ** 2) / 2, sigma=sigma, size=size)


def _rush_multiplier(t: np.ndarray) -> np.ndarray:
    multiplier = np.ones_like(t, dtype=float)
    for start, end in RUSH_HOURS:
        multiplier[(t >= start) & (t < end)] = RUSH_FACTOR
    return multiplier


def simulate_route(
    departure_s: int,
    legs: list[LegInput],
    return_travel_s: int,
    runs: int = 400,
    seed: int | None = 42,
) -> RouteRisk:
    rng = np.random.default_rng(seed)
    day_factor = _lognormal(rng, DAY_SIGMA, runs)
    t = np.full(runs, float(departure_s))

    probabilities, p50, p90 = [], [], []
    for leg in legs:
        noise = _lognormal(rng, LEG_SIGMA, runs) * day_factor * _rush_multiplier(t)
        arrival = t + leg.travel_s * noise
        if leg.tw_start_s is not None:
            arrival = np.maximum(arrival, leg.tw_start_s)
        if leg.tw_end_s is not None:
            probabilities.append(float(np.mean(arrival <= leg.tw_end_s)))
        else:
            probabilities.append(1.0)
        p50.append(int(np.percentile(arrival, 50)))
        p90.append(int(np.percentile(arrival, 90)))

        if leg.service_s > 0:
            service = rng.gamma(SERVICE_SHAPE, leg.service_s / SERVICE_SHAPE, runs)
        else:
            service = np.zeros(runs)
        t = arrival + service

    noise = _lognormal(rng, LEG_SIGMA, runs) * day_factor * _rush_multiplier(t)
    back = t + return_travel_s * noise

    return RouteRisk(
        on_time_probability=probabilities,
        arrival_p50_s=p50,
        arrival_p90_s=p90,
        return_p50_s=int(np.percentile(back, 50)),
        return_p90_s=int(np.percentile(back, 90)),
    )
