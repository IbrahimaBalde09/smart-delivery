from datetime import time

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from .osrm import get_osrm_matrix
from .utils import haversine_distance_km


AVERAGE_SPEED_KMH = 30
START_HOUR = 8
START_MINUTE = 0


def minutes_to_time(total_minutes: int) -> time:
    total_minutes = max(0, min(total_minutes, 23 * 60 + 59))
    hour = total_minutes // 60
    minute = total_minutes % 60
    return time(hour=hour, minute=minute)


def estimate_required_vehicles(orders, vehicles):
    if not orders or not vehicles:
        return vehicles

    total_demand = sum(float(order.demand_kg) for order in orders)
    avg_capacity = sum(float(vehicle.capacity_kg) for vehicle in vehicles) / len(vehicles)

    if avg_capacity <= 0:
        return vehicles

    estimated = int(total_demand / avg_capacity) + 1

    return vehicles[:min(len(vehicles), estimated)]


def build_locations(depot, orders):
    locations = [(float(depot.latitude), float(depot.longitude))]

    for order in orders:
        locations.append((float(order.latitude), float(order.longitude)))

    return locations


def build_fallback_matrices(locations):
    distance_matrix_m = []
    duration_matrix_s = []

    for i in range(len(locations)):
        distance_row = []
        duration_row = []

        for j in range(len(locations)):
            if i == j:
                distance_row.append(0)
                duration_row.append(0)
            else:
                distance_km = haversine_distance_km(
                    locations[i][0],
                    locations[i][1],
                    locations[j][0],
                    locations[j][1],
                )

                distance_m = int(distance_km * 1000)
                duration_s = int((distance_km / AVERAGE_SPEED_KMH) * 3600)

                distance_row.append(distance_m)
                duration_row.append(duration_s)

        distance_matrix_m.append(distance_row)
        duration_matrix_s.append(duration_row)

    return distance_matrix_m, duration_matrix_s


def clean_matrix(matrix):
    cleaned = []

    for row in matrix:
        cleaned_row = []

        for value in row:
            if value is None:
                cleaned_row.append(0)
            else:
                cleaned_row.append(int(value))

        cleaned.append(cleaned_row)

    return cleaned


def solve_vrp_ortools(depot, orders, vehicles):
    if not orders or not vehicles:
        return []

    available_vehicles = estimate_required_vehicles(orders, list(vehicles))

    locations = build_locations(depot, orders)

    distance_matrix_m, duration_matrix_s = get_osrm_matrix(locations)

    if distance_matrix_m is None or duration_matrix_s is None:
        distance_matrix_m, duration_matrix_s = build_fallback_matrices(locations)
    else:
        distance_matrix_m = clean_matrix(distance_matrix_m)
        duration_matrix_s = clean_matrix(duration_matrix_s)

    manager = pywrapcp.RoutingIndexManager(
        len(distance_matrix_m),
        len(available_vehicles),
        0,
    )

    routing = pywrapcp.RoutingModel(manager)

    def distance_callback(from_index, to_index):
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)

        return distance_matrix_m[from_node][to_node]

    distance_callback_index = routing.RegisterTransitCallback(distance_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(distance_callback_index)

    demands = [0] + [int(float(order.demand_kg)) for order in orders]
    capacities = [int(float(vehicle.capacity_kg)) for vehicle in available_vehicles]

    def demand_callback(from_index):
        from_node = manager.IndexToNode(from_index)
        return demands[from_node]

    demand_callback_index = routing.RegisterUnaryTransitCallback(demand_callback)

    routing.AddDimensionWithVehicleCapacity(
        demand_callback_index,
        0,
        capacities,
        True,
        "Capacity",
    )

    search_parameters = pywrapcp.DefaultRoutingSearchParameters()
    search_parameters.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    )
    search_parameters.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    search_parameters.time_limit.seconds = 10

    solution = routing.SolveWithParameters(search_parameters)

    if not solution:
        return []

    routes = []

    for vehicle_index, vehicle in enumerate(available_vehicles):
        index = routing.Start(vehicle_index)

        route_orders = []
        route_distance_m = 0
        current_minutes = START_HOUR * 60 + START_MINUTE

        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            previous_index = index

            index = solution.Value(routing.NextVar(index))
            next_node = manager.IndexToNode(index)

            distance_m = distance_matrix_m[node][next_node]
            duration_s = duration_matrix_s[node][next_node]

            route_distance_m += distance_m

            if next_node != 0:
                travel_minutes = int(duration_s / 60)

                current_minutes += travel_minutes

                order = orders[next_node - 1]

                arrival_minutes = current_minutes
                departure_minutes = arrival_minutes + int(order.service_time_minutes)

                route_orders.append(
                    {
                        "order": order,
                        "estimated_arrival_time": minutes_to_time(arrival_minutes),
                        "estimated_departure_time": minutes_to_time(departure_minutes),
                    }
                )

                current_minutes = departure_minutes

        if route_orders:
            routes.append(
                {
                    "vehicle": vehicle,
                    "orders": route_orders,
                    "distance_km": round(route_distance_m / 1000, 2),
                    "duration_minutes": current_minutes - (START_HOUR * 60 + START_MINUTE),
                }
            )

    return routes