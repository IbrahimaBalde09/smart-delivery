"""Solveur de tournées (CVRPTW) basé sur Google OR-Tools.

Le module est volontairement indépendant de Django : il travaille sur des
dataclasses simples, ce qui le rend testable et réutilisable.

Contraintes prises en compte
----------------------------
* capacité en poids **et** en volume de chaque véhicule ;
* nombre maximal d'arrêts par véhicule ;
* créneaux de livraison des clients (fenêtres de temps dures) ;
* horaires de service des chauffeurs et d'ouverture du dépôt ;
* temps de service sur place ;
* flotte hétérogène (coût au km, coût fixe journalier) ;
* commandes non livrables : elles sont écartées avec une pénalité
  (proportionnelle à leur priorité) au lieu de rendre le problème infaisable.

Objectifs
---------
* ``cost``     : coût réel = km × coût/km + temps de conduite × coût horaire + coût fixe ;
* ``distance`` : kilomètres totaux ;
* ``balanced`` : coût + pénalité sur la tournée la plus longue (équilibrage).
"""

from __future__ import annotations

import math
import time as time_module
from dataclasses import dataclass, field

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

DAY_SECONDS = 24 * 3600
MAX_WAIT_SECONDS = 4 * 3600
DROP_PENALTY = 10_000_000  # ≫ coût de n'importe quelle tournée


@dataclass
class StopInput:
    id: int
    lat: float
    lon: float
    demand_kg: float
    volume_m3: float = 0.0
    service_s: int = 600
    tw_start_s: int | None = None
    tw_end_s: int | None = None
    priority: int = 1


@dataclass
class VehicleInput:
    id: int
    capacity_kg: float
    capacity_m3: float = 0.0  # 0 = non contraint
    max_stops: int = 25
    shift_start_s: int = 8 * 3600
    shift_end_s: int = 18 * 3600
    cost_per_km: float = 0.45
    fixed_cost: float = 60.0


@dataclass
class Problem:
    depot_lat: float
    depot_lon: float
    stops: list[StopInput]
    vehicles: list[VehicleInput]
    distance_m: list[list[int]]
    duration_s: list[list[int]]
    depot_open_s: int = 6 * 3600
    depot_close_s: int = 21 * 3600
    objective: str = "cost"
    time_limit_s: int = 10
    driver_cost_per_hour: float = 24.0


@dataclass
class PlannedStop:
    stop_id: int
    arrival_s: int
    departure_s: int
    wait_s: int
    travel_s: int
    distance_from_previous_m: int
    load_after_kg: float


@dataclass
class PlannedRoute:
    vehicle_id: int
    stops: list[PlannedStop]
    start_s: int
    end_s: int
    distance_m: int
    load_kg: float
    volume_m3: float
    cost_eur: float
    return_travel_s: int = 0

    @property
    def duration_s(self) -> int:
        return self.end_s - self.start_s


@dataclass
class Solution:
    routes: list[PlannedRoute]
    dropped: list[int]
    stats: dict = field(default_factory=dict)

    @property
    def distance_m(self) -> int:
        return sum(route.distance_m for route in self.routes)

    @property
    def cost_eur(self) -> float:
        return round(sum(route.cost_eur for route in self.routes), 2)


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------

def route_cost(vehicle: VehicleInput, distance_m: int, driving_s: int, driver_cost_per_hour: float) -> float:
    return (
        vehicle.fixed_cost
        + vehicle.cost_per_km * distance_m / 1000
        + driver_cost_per_hour * driving_s / 3600
    )


def _schedule(problem: Problem, vehicle: VehicleInput, sequence: list[int], start_s: int) -> PlannedRoute:
    """Calcule l'horaire « au plus tôt » d'une séquence de nœuds (1..n)."""
    stops_by_node = problem.stops
    t = start_s
    previous = 0
    load = 0.0
    volume = 0.0
    distance = 0
    driving = 0
    planned = []

    for node in sequence:
        stop = stops_by_node[node - 1]
        travel = problem.duration_s[previous][node]
        leg = problem.distance_m[previous][node]
        raw_arrival = t + travel
        tw_start = stop.tw_start_s if stop.tw_start_s is not None else problem.depot_open_s
        arrival = max(raw_arrival, tw_start)
        load += stop.demand_kg
        volume += stop.volume_m3
        distance += leg
        driving += travel
        planned.append(
            PlannedStop(
                stop_id=stop.id,
                arrival_s=arrival,
                departure_s=arrival + stop.service_s,
                wait_s=arrival - raw_arrival,
                travel_s=travel,
                distance_from_previous_m=leg,
                load_after_kg=round(load, 2),
            )
        )
        t = arrival + stop.service_s
        previous = node

    back = problem.duration_s[previous][0]
    distance += problem.distance_m[previous][0]
    driving += back
    end = t + back

    return PlannedRoute(
        vehicle_id=vehicle.id,
        stops=planned,
        start_s=start_s,
        end_s=end,
        distance_m=distance,
        load_kg=round(load, 2),
        volume_m3=round(volume, 2),
        cost_eur=round(route_cost(vehicle, distance, driving, problem.driver_cost_per_hour), 2),
        return_travel_s=back,
    )


# ---------------------------------------------------------------------------
# Solveur principal
# ---------------------------------------------------------------------------

def solve(problem: Problem) -> Solution:
    started = time_module.perf_counter()
    stops = problem.stops
    vehicles = problem.vehicles
    if not stops or not vehicles:
        return Solution(routes=[], dropped=[s.id for s in stops], stats={"status": "empty"})

    n_nodes = len(stops) + 1
    manager = pywrapcp.RoutingIndexManager(n_nodes, len(vehicles), 0)
    routing = pywrapcp.RoutingModel(manager)

    distance = problem.distance_m
    duration = problem.duration_s
    service = [0] + [s.service_s for s in stops]

    # --- Coût des arcs (par véhicule : la flotte est hétérogène) -------------
    def make_cost_callback(vehicle: VehicleInput):
        if problem.objective == "distance":
            def cost(from_index, to_index):
                return distance[manager.IndexToNode(from_index)][manager.IndexToNode(to_index)]
        else:
            per_m = vehicle.cost_per_km / 1000 * 100  # centimes / m
            per_s = problem.driver_cost_per_hour / 3600 * 100  # centimes / s

            def cost(from_index, to_index):
                i = manager.IndexToNode(from_index)
                j = manager.IndexToNode(to_index)
                return int(round(distance[i][j] * per_m + duration[i][j] * per_s))
        return routing.RegisterTransitCallback(cost)

    cost_callbacks = {}
    for v, vehicle in enumerate(vehicles):
        signature = (vehicle.cost_per_km,)
        if signature not in cost_callbacks:
            cost_callbacks[signature] = make_cost_callback(vehicle)
        routing.SetArcCostEvaluatorOfVehicle(cost_callbacks[signature], v)
        if problem.objective != "distance":
            routing.SetFixedCostOfVehicle(int(round(vehicle.fixed_cost * 100)), v)

    # --- Capacités ----------------------------------------------------------
    demands = [0] + [int(math.ceil(s.demand_kg)) for s in stops]
    weight_cb = routing.RegisterUnaryTransitCallback(lambda index: demands[manager.IndexToNode(index)])
    routing.AddDimensionWithVehicleCapacity(
        weight_cb, 0, [int(math.floor(v.capacity_kg)) for v in vehicles], True, "Weight"
    )

    if any(v.capacity_m3 > 0 for v in vehicles):
        volumes = [0] + [int(math.ceil(s.volume_m3 * 100)) for s in stops]
        big = sum(volumes) + 1
        volume_cb = routing.RegisterUnaryTransitCallback(lambda index: volumes[manager.IndexToNode(index)])
        routing.AddDimensionWithVehicleCapacity(
            volume_cb,
            0,
            [int(v.capacity_m3 * 100) if v.capacity_m3 > 0 else big for v in vehicles],
            True,
            "Volume",
        )

    count_cb = routing.RegisterUnaryTransitCallback(lambda index: 0 if manager.IndexToNode(index) == 0 else 1)
    routing.AddDimensionWithVehicleCapacity(count_cb, 0, [v.max_stops for v in vehicles], True, "Stops")

    # --- Temps : trajet + service, attente autorisée --------------------------
    def time_callback(from_index, to_index):
        i = manager.IndexToNode(from_index)
        j = manager.IndexToNode(to_index)
        return service[i] + duration[i][j]

    time_cb = routing.RegisterTransitCallback(time_callback)
    routing.AddDimension(time_cb, MAX_WAIT_SECONDS, DAY_SECONDS, False, "Time")
    time_dim = routing.GetDimensionOrDie("Time")

    for node, stop in enumerate(stops, start=1):
        start = stop.tw_start_s if stop.tw_start_s is not None else problem.depot_open_s
        end = stop.tw_end_s if stop.tw_end_s is not None else problem.depot_close_s
        time_dim.CumulVar(manager.NodeToIndex(node)).SetRange(start, max(start, end))
        # Une commande peut être écartée, mais cela coûte très cher.
        routing.AddDisjunction([manager.NodeToIndex(node)], DROP_PENALTY * max(1, stop.priority))

    for v, vehicle in enumerate(vehicles):
        start_var = time_dim.CumulVar(routing.Start(v))
        end_var = time_dim.CumulVar(routing.End(v))
        start_var.SetRange(max(vehicle.shift_start_s, problem.depot_open_s), vehicle.shift_end_s)
        end_var.SetRange(vehicle.shift_start_s, min(vehicle.shift_end_s, problem.depot_close_s))
        # Partir le plus tard possible et rentrer au plus tôt : pas d'attente inutile.
        routing.AddVariableMaximizedByFinalizer(start_var)
        routing.AddVariableMinimizedByFinalizer(end_var)

    if problem.objective == "balanced":
        time_dim.SetGlobalSpanCostCoefficient(40)

    # --- Recherche -----------------------------------------------------------
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.FromSeconds(max(1, int(problem.time_limit_s)))

    assignment = routing.SolveWithParameters(params)
    elapsed = round(time_module.perf_counter() - started, 2)

    if assignment is None:
        return Solution(
            routes=[],
            dropped=[s.id for s in stops],
            stats={"status": "no_solution", "wall_time_s": elapsed},
        )

    routes: list[PlannedRoute] = []
    visited: set[int] = set()
    for v, vehicle in enumerate(vehicles):
        index = routing.Start(v)
        start_s = assignment.Min(time_dim.CumulVar(index))
        sequence = []
        index = assignment.Value(routing.NextVar(index))
        while not routing.IsEnd(index):
            sequence.append(manager.IndexToNode(index))
            index = assignment.Value(routing.NextVar(index))
        if sequence:
            visited.update(sequence)
            routes.append(_schedule(problem, vehicle, sequence, start_s))

    dropped = [stops[node - 1].id for node in range(1, n_nodes) if node not in visited]

    return Solution(
        routes=routes,
        dropped=dropped,
        stats={
            "status": "ok",
            "objective_value": assignment.ObjectiveValue(),
            "wall_time_s": elapsed,
            "vehicles_available": len(vehicles),
            "vehicles_used": len(routes),
            "first_solution": "PARALLEL_CHEAPEST_INSERTION",
            "metaheuristic": "GUIDED_LOCAL_SEARCH",
        },
    )


# ---------------------------------------------------------------------------
# Référence : planification « manuelle » (plus proche voisin)
# ---------------------------------------------------------------------------

def nearest_neighbour_baseline(problem: Problem, stop_ids: set[int] | None = None) -> Solution:
    """Heuristique gloutonne, proche de ce que fait un planificateur à la main.

    Chaque véhicule (le plus gros d'abord) part du dépôt et va au client non
    servi le plus proche qui reste faisable : capacité, créneau du client et
    retour avant la fin de service. Aucune optimisation globale n'est faite.
    Sert de point de comparaison pour mesurer le gain réel.
    """
    remaining = {
        node for node, stop in enumerate(problem.stops, start=1)
        if stop_ids is None or stop.id in stop_ids
    }
    vehicles = sorted(problem.vehicles, key=lambda v: v.capacity_kg, reverse=True)
    routes = []

    for vehicle in vehicles:
        if not remaining:
            break
        current = 0
        load = volume = 0.0
        start = max(vehicle.shift_start_s, problem.depot_open_s)
        end_limit = min(vehicle.shift_end_s, problem.depot_close_s)
        t = start
        sequence = []
        while remaining and len(sequence) < vehicle.max_stops:
            best, best_dist, best_departure = None, None, None
            for node in remaining:
                stop = problem.stops[node - 1]
                if load + stop.demand_kg > vehicle.capacity_kg:
                    continue
                if vehicle.capacity_m3 > 0 and volume + stop.volume_m3 > vehicle.capacity_m3:
                    continue
                tw_start = stop.tw_start_s if stop.tw_start_s is not None else problem.depot_open_s
                tw_end = stop.tw_end_s if stop.tw_end_s is not None else problem.depot_close_s
                arrival = max(t + problem.duration_s[current][node], tw_start)
                departure = arrival + stop.service_s
                if arrival > tw_end or arrival - (t + problem.duration_s[current][node]) > MAX_WAIT_SECONDS:
                    continue
                if departure + problem.duration_s[node][0] > end_limit:
                    continue
                dist = problem.distance_m[current][node]
                if best is None or dist < best_dist:
                    best, best_dist, best_departure = node, dist, departure
            if best is None:
                break
            sequence.append(best)
            remaining.discard(best)
            load += problem.stops[best - 1].demand_kg
            volume += problem.stops[best - 1].volume_m3
            t = best_departure
            current = best
        if sequence:
            routes.append(_schedule(problem, vehicle, sequence, start))

    return Solution(
        routes=routes,
        dropped=[problem.stops[node - 1].id for node in remaining],
        stats={"status": "baseline"},
    )
