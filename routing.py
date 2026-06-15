import math
from geopy.distance import geodesic


def haversine_distance(lat1, lng1, lat2, lng2):
    return geodesic((lat1, lng1), (lat2, lng2)).kilometers


def parse_time_to_minutes(time_str):
    h, m = map(int, time_str.split(':'))
    return h * 60 + m


def calculate_travel_time_minutes(distance_km, avg_speed_kmh=50):
    return (distance_km / avg_speed_kmh) * 60


def estimate_service_time_minutes(weight):
    return 15 + max(0, (weight - 1000) / 500 * 5)


def check_time_window_feasible(route_orders, current_time_minutes=480, depot_lat=31.2304, depot_lng=121.4737):
    """
    检查路线时间窗口是否可行（含仓库到第一站的路程）
    current_time_minutes: 从8:00(480分钟)开始
    """
    result = check_time_window_with_reason(route_orders, current_time_minutes, depot_lat, depot_lng)
    return result['ok']


def check_time_window_with_reason(route_orders, current_time_minutes=480, depot_lat=31.2304, depot_lng=121.4737):
    """
    检查路线时间窗口是否可行，并返回详细原因
    """
    time = current_time_minutes
    current_lat, current_lng = depot_lat, depot_lng
    current_label = '仓库'

    for i, order in enumerate(route_orders):
        dist = haversine_distance(current_lat, current_lng, order.pickup_lat, order.pickup_lng)
        travel_to_pickup = calculate_travel_time_minutes(dist)
        arrival_minutes = time + travel_to_pickup

        pickup_start = parse_time_to_minutes(order.pickup_window_start)
        pickup_end = parse_time_to_minutes(order.pickup_window_end)

        if arrival_minutes > pickup_end:
            arrival_str = f"{int(arrival_minutes//60):02d}:{int(arrival_minutes%60):02d}"
            return {
                'ok': False,
                'order_no': order.order_no,
                'reason': (f"订单 [{order.order_no}] 提货时间窗冲突：\n"
                          f"从 {current_label} 行驶 {dist:.1f}km（约{travel_to_pickup:.0f}分钟）后，"
                          f"预计到达提货地时间为 {arrival_str}，\n"
                          f"已超过提货截止时间 {order.pickup_window_end}")
            }

        if arrival_minutes < pickup_start:
            time = pickup_start
        else:
            time = arrival_minutes

        pickup_service = estimate_service_time_minutes(order.weight)
        time += pickup_service

        delivery_dist = haversine_distance(
            order.pickup_lat, order.pickup_lng,
            order.delivery_lat, order.delivery_lng
        )
        delivery_travel = calculate_travel_time_minutes(delivery_dist)
        time += delivery_travel

        delivery_service = estimate_service_time_minutes(order.weight)
        time += delivery_service

        current_lat, current_lng = order.delivery_lat, order.delivery_lng
        current_label = f"订单[{order.order_no}]送货地"

    return {'ok': True}


def nearest_neighbor_route(orders, depot_lat=31.2304, depot_lng=121.4737):
    """
    使用最近邻算法优化路线顺序
    """
    if not orders:
        return []

    unvisited = orders[:]
    route = []
    current_lat, current_lng = depot_lat, depot_lng

    while unvisited:
        min_dist = float('inf')
        nearest_idx = 0
        for i, order in enumerate(unvisited):
            dist = haversine_distance(current_lat, current_lng, order.pickup_lat, order.pickup_lng)
            if dist < min_dist:
                min_dist = dist
                nearest_idx = i

        next_order = unvisited.pop(nearest_idx)
        route.append(next_order)
        current_lat, current_lng = next_order.delivery_lat, next_order.delivery_lng

    max_iterations = 50
    improved = True
    iteration = 0

    while improved and iteration < max_iterations:
        improved = False
        iteration += 1
        for i in range(len(route)):
            for j in range(i + 1, len(route)):
                new_route = route[:]
                new_route[i], new_route[j] = new_route[j], new_route[i]

                original_dist = calculate_total_route_distance(route)
                new_dist = calculate_total_route_distance(new_route)

                if new_dist < original_dist and check_time_window_feasible(new_route):
                    route = new_route
                    improved = True

    return route


def calculate_total_route_distance(orders, depot_lat=31.2304, depot_lng=121.4737):
    """
    计算总行驶距离（仓库出发，最后回到仓库）
    """
    if not orders:
        return 0.0

    total = 0.0
    current_lat, current_lng = depot_lat, depot_lng

    for order in orders:
        total += haversine_distance(current_lat, current_lng, order.pickup_lat, order.pickup_lng)
        total += haversine_distance(order.pickup_lat, order.pickup_lng, order.delivery_lat, order.delivery_lng)
        current_lat, current_lng = order.delivery_lat, order.delivery_lng

    total += haversine_distance(current_lat, current_lng, depot_lat, depot_lng)
    return round(total, 2)


def greedy_assign_orders(trucks, orders):
    """
    贪心算法分配订单到卡车
    返回: {truck_id: [orders...], ...}
    """
    assignments = {truck.id: [] for truck in trucks}
    truck_loads = {truck.id: {'weight': 0, 'volume': 0} for truck in trucks}

    sorted_orders = sorted(orders, key=lambda o: (-o.weight, -o.volume))
    unassigned = []

    for order in sorted_orders:
        assigned = False
        candidate_trucks = []

        for truck in trucks:
            new_weight = truck_loads[truck.id]['weight'] + order.weight
            new_volume = truck_loads[truck.id]['volume'] + order.volume

            if new_weight <= truck.max_weight and new_volume <= truck.max_volume:
                temp_orders = assignments[truck.id] + [order]
                if check_time_window_feasible(temp_orders):
                    current_dist = calculate_total_route_distance(assignments[truck.id])
                    new_dist = calculate_total_route_distance(temp_orders)
                    added_dist = new_dist - current_dist
                    candidate_trucks.append((added_dist, truck))

        if candidate_trucks:
            candidate_trucks.sort(key=lambda x: x[0])
            chosen_truck = candidate_trucks[0][1]
            assignments[chosen_truck.id].append(order)
            truck_loads[chosen_truck.id]['weight'] += order.weight
            truck_loads[chosen_truck.id]['volume'] += order.volume
            assigned = True

        if not assigned:
            unassigned.append(order)

    result = {}
    for truck in trucks:
        truck_orders = assignments[truck.id]
        optimized_route = nearest_neighbor_route(truck_orders)
        result[truck.id] = optimized_route

    return result, unassigned


def get_route_waypoints(orders, depot_lat=31.2304, depot_lng=121.4737):
    """
    获取路径的所有经纬度点，用于地图绘制
    """
    waypoints = [(depot_lat, depot_lng, '仓库 (起点)')]

    for idx, order in enumerate(orders):
        waypoints.append((order.pickup_lat, order.pickup_lng,
                          f'{idx + 1}. 提货: {order.pickup_location} [{order.order_no}]'))
        waypoints.append((order.delivery_lat, order.delivery_lng,
                          f'{idx + 1}. 送货: {order.delivery_location} [{order.order_no}]'))

    waypoints.append((depot_lat, depot_lng, '仓库 (终点)'))
    return waypoints
