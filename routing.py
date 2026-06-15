import math
from geopy.distance import geodesic


def haversine_distance(lat1, lng1, lat2, lng2):
    return geodesic((lat1, lng1), (lat2, lng2)).kilometers


def parse_time_to_minutes(time_str):
    try:
        if isinstance(time_str, str) and ':' in time_str:
            parts = time_str.split(':')
            return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        pass
    return 480


def minutes_to_hhmm(minutes):
    minutes = int(max(0, min(minutes, 24 * 60 - 1)))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def calculate_travel_time_minutes(distance_km, avg_speed_kmh=50):
    return (distance_km / avg_speed_kmh) * 60


def estimate_service_time_minutes(weight):
    return 15 + max(0, (weight - 1000) / 500 * 5)


def check_time_window_feasible(route_orders, current_time_minutes=480, depot_lat=31.2304, depot_lng=121.4737):
    result = check_time_window_with_reason(route_orders, current_time_minutes, depot_lat, depot_lng)
    return result['ok']


def check_time_window_with_reason(route_orders, current_time_minutes=480, depot_lat=31.2304, depot_lng=121.4737):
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
            arrival_str = minutes_to_hhmm(arrival_minutes)
            return {
                'ok': False,
                'order_no': getattr(order, 'order_no', f'订单{i+1}'),
                'reason': (f"订单 [{getattr(order, 'order_no', i+1)}] 提货时间窗冲突：\n"
                          f"从 {current_label} 行驶 {dist:.1f}km（约{travel_to_pickup:.0f}分钟）后，"
                          f"预计到达提货地时间为 {arrival_str}，\n"
                          f"已超过提货截止时间 {order.pickup_window_end}"),
                'arrival_minutes': arrival_minutes,
                'pickup_end_minutes': pickup_end,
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
        current_label = f"订单[{getattr(order, 'order_no', i+1)}]送货地"

    return {'ok': True}


def build_route_timeline(route_orders, current_time_minutes=480, depot_lat=31.2304, depot_lng=121.4737):
    """
    构建完整路线时间轴，返回每个节点的详细信息
    每个节点包含: type(depot/pickup/delivery), location, arrival_time,
                start_time, end_time, slack_minutes, is_risky, order_no, distance_km
    """
    timeline = []
    time = current_time_minutes
    current_lat, current_lng = depot_lat, depot_lng

    timeline.append({
        'type': 'depot',
        'label': '仓库出发',
        'location': '车队仓库（上海）',
        'lat': depot_lat,
        'lng': depot_lng,
        'arrival_time': minutes_to_hhmm(time),
        'start_time': minutes_to_hhmm(time),
        'end_time': minutes_to_hhmm(time),
        'slack_minutes': 0,
        'is_risky': False,
        'distance_km': 0,
        'order_no': None,
        'order_idx': None,
    })

    for idx, order in enumerate(route_orders):
        pickup_dist = haversine_distance(current_lat, current_lng, order.pickup_lat, order.pickup_lng)
        travel_to_pickup = calculate_travel_time_minutes(pickup_dist)
        arrival_pickup = time + travel_to_pickup

        pickup_start = parse_time_to_minutes(order.pickup_window_start)
        pickup_end = parse_time_to_minutes(order.pickup_window_end)
        pickup_service = estimate_service_time_minutes(order.weight)

        if arrival_pickup < pickup_start:
            actual_pickup_start = pickup_start
            slack = pickup_start - arrival_pickup
        else:
            actual_pickup_start = arrival_pickup
            slack = pickup_end - arrival_pickup

        is_risky = slack < 15

        pickup_finish = actual_pickup_start + pickup_service

        timeline.append({
            'type': 'pickup',
            'label': f'{idx+1}. 提货',
            'location': order.pickup_location,
            'lat': order.pickup_lat,
            'lng': order.pickup_lng,
            'arrival_time': minutes_to_hhmm(arrival_pickup),
            'start_time': minutes_to_hhmm(actual_pickup_start),
            'end_time': minutes_to_hhmm(pickup_finish),
            'window_start': order.pickup_window_start,
            'window_end': order.pickup_window_end,
            'slack_minutes': int(slack),
            'is_risky': is_risky,
            'distance_km': round(pickup_dist, 1),
            'order_no': order.order_no,
            'order_idx': idx + 1,
            'weight': order.weight,
            'volume': order.volume,
        })

        delivery_dist = haversine_distance(order.pickup_lat, order.pickup_lng,
                                           order.delivery_lat, order.delivery_lng)
        delivery_travel = calculate_travel_time_minutes(delivery_dist)
        arrival_delivery = pickup_finish + delivery_travel
        delivery_service = estimate_service_time_minutes(order.weight)
        delivery_finish = arrival_delivery + delivery_service

        timeline.append({
            'type': 'delivery',
            'label': f'{idx+1}. 送货',
            'location': order.delivery_location,
            'lat': order.delivery_lat,
            'lng': order.delivery_lng,
            'arrival_time': minutes_to_hhmm(arrival_delivery),
            'start_time': minutes_to_hhmm(arrival_delivery),
            'end_time': minutes_to_hhmm(delivery_finish),
            'slack_minutes': None,
            'is_risky': False,
            'distance_km': round(delivery_dist, 1),
            'order_no': order.order_no,
            'order_idx': idx + 1,
            'weight': order.weight,
            'volume': order.volume,
        })

        current_lat, current_lng = order.delivery_lat, order.delivery_lng
        time = delivery_finish

    return_dist = haversine_distance(current_lat, current_lng, depot_lat, depot_lng)
    return_travel = calculate_travel_time_minutes(return_dist)
    arrival_back = time + return_travel

    timeline.append({
        'type': 'depot_return',
        'label': '返回仓库',
        'location': '车队仓库（上海）',
        'lat': depot_lat,
        'lng': depot_lng,
        'arrival_time': minutes_to_hhmm(arrival_back),
        'start_time': minutes_to_hhmm(time),
        'end_time': minutes_to_hhmm(arrival_back),
        'slack_minutes': 0,
        'is_risky': False,
        'distance_km': round(return_dist, 1),
        'order_no': None,
        'order_idx': None,
    })

    on_time_count = sum(1 for n in timeline if n['type'] == 'pickup' and not n['is_risky'])
    pickup_count = sum(1 for n in timeline if n['type'] == 'pickup')
    on_time_rate = round(on_time_count / pickup_count * 100, 1) if pickup_count > 0 else 100.0

    total_distance_km = round(calculate_total_route_distance(route_orders, depot_lat, depot_lng), 2)
    end_min = parse_time_to_minutes(timeline[-1]['end_time']) if timeline else current_time_minutes
    total_duration_minutes = int(end_min - current_time_minutes)
    total_duration_hours = round(total_duration_minutes / 60, 1)

    risky_orders = [
        {
            'type': n['type'],
            'order_no': n['order_no'],
            'order_idx': n['order_idx'],
            'location': n['location'],
            'arrival_time': n['arrival_time'],
            'start_time': n['start_time'],
            'end_time': n['end_time'],
            'window_start': n.get('window_start', ''),
            'window_end': n.get('window_end', ''),
            'slack_minutes': n['slack_minutes'],
            'is_risky': n['is_risky'],
            'weight': n.get('weight'),
            'volume': n.get('volume'),
        }
        for n in timeline if n['type'] == 'pickup' and n['is_risky']
    ]

    return {
        'timeline': timeline,
        'on_time_rate': on_time_rate,
        'risky_orders': risky_orders,
        'start_time': timeline[0]['start_time'],
        'end_time': timeline[-1]['end_time'],
        'total_distance_km': total_distance_km,
        'total_duration_minutes': total_duration_minutes,
        'total_duration_hours': total_duration_hours,
    }


def nearest_neighbor_route(orders, depot_lat=31.2304, depot_lng=121.4737):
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


def diagnose_unassigned_order(order, trucks, existing_assignments, truck_loads, depot_lat, depot_lng):
    """
    诊断一个订单无法分配的具体原因
    """
    reasons = []

    any_capacity_ok = False
    any_time_ok = False
    candidates = []

    for truck in trucks:
        current_weight = truck_loads[truck.id]['weight']
        current_volume = truck_loads[truck.id]['volume']
        new_weight = current_weight + order.weight
        new_volume = current_volume + order.volume

        capacity_ok = new_weight <= truck.max_weight and new_volume <= truck.max_volume
        if capacity_ok:
            any_capacity_ok = True

            temp_orders = existing_assignments[truck.id] + [order]
            time_check = check_time_window_with_reason(temp_orders, 480, depot_lat, depot_lng)
            if time_check['ok']:
                any_time_ok = True
                candidates.append(truck.name)
            else:
                if len(temp_orders) > 1:
                    reasons.append(f"{truck.name}: {time_check.get('reason', '时间窗不可行').split(chr(10))[0]}")
                else:
                    reasons.append(f"{truck.name}: 单独行驶即超时（{time_check.get('reason', '').split(chr(10))[-1].strip()}")
        else:
            over_w = max(0, new_weight - truck.max_weight)
            over_v = max(0, new_volume - truck.max_volume)
            parts = []
            if over_w > 0:
                parts.append(f"超載 {(over_w/1000):.2f}t")
            if over_v > 0:
                parts.append(f"超容 {over_v:.1f}m³")
            reasons.append(f"{truck.name}: {'、'.join(parts)}")

    if not any_capacity_ok:
        primary = "所有卡车容量不足（重量/容积均超限）"
    elif not any_time_ok:
        primary = "所有卡车路线加入后时间窗冲突"
    else:
        primary = "综合约束冲突"

    return {
        'primary': primary,
        'details': reasons[:3],
    }


def greedy_assign_orders(trucks, orders, locked_truck_ids=None, locked_order_ids=None,
                         existing_assignments=None, depot_lat=31.2304, depot_lng=121.4737):
    """
    支持锁定的贪心分配算法
    - locked_truck_ids: 这些卡车保持现状，不参与新分配
    - locked_order_ids: 这些订单保持现状，不再重分配
    - existing_assignments: {truck_id: [orders...]} 当前已有的分配（锁定的卡车/订单要包含在内）
    """
    locked_truck_ids = set(locked_truck_ids or [])
    locked_order_ids = set(locked_order_ids or [])
    existing_assignments = existing_assignments or {}

    assignments = {truck.id: list(existing_assignments.get(truck.id, [])) for truck in trucks}
    truck_loads = {}
    for truck in trucks:
        orders_on_truck = assignments[truck.id]
        truck_loads[truck.id] = {
            'weight': sum(o.weight for o in orders_on_truck),
            'volume': sum(o.volume for o in orders_on_truck),
        }

    available_trucks = [t for t in trucks if t.id not in locked_truck_ids]
    locked_orders_set = set()
    for tid, ords in assignments.items():
        for o in ords:
            locked_orders_set.add(o.id)

    pool_orders = [o for o in orders if o.id not in locked_orders_set and o.id not in locked_order_ids]
    sorted_orders = sorted(pool_orders, key=lambda o: (-o.weight, -o.volume))
    unassigned = []
    unassigned_reasons = {}

    for order in sorted_orders:
        assigned = False
        candidate_trucks = []

        for truck in available_trucks:
            new_weight = truck_loads[truck.id]['weight'] + order.weight
            new_volume = truck_loads[truck.id]['volume'] + order.volume

            if new_weight <= truck.max_weight and new_volume <= truck.max_volume:
                temp_orders = assignments[truck.id] + [order]
                if check_time_window_feasible(temp_orders, 480, depot_lat, depot_lng):
                    current_dist = calculate_total_route_distance(assignments[truck.id], depot_lat, depot_lng)
                    new_dist = calculate_total_route_distance(temp_orders, depot_lat, depot_lng)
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
            diagnosis = diagnose_unassigned_order(order, trucks, assignments, truck_loads, depot_lat, depot_lng)
            unassigned_reasons[order.id] = diagnosis

    result = {}
    for truck in trucks:
        truck_orders = assignments[truck.id]
        has_fixed_orders = bool(existing_assignments.get(truck.id))
        if truck.id in locked_truck_ids or has_fixed_orders:
            result[truck.id] = list(truck_orders)
        else:
            optimized_route = nearest_neighbor_route(truck_orders, depot_lat, depot_lng)
            result[truck.id] = optimized_route

    return result, unassigned, unassigned_reasons


def get_route_waypoints(orders, depot_lat=31.2304, depot_lng=121.4737, timeline_info=None):
    """
    获取路径的所有经纬度点，用于地图绘制，附带时间信息
    """
    timeline_nodes = {}
    if timeline_info:
        for n in timeline_info.get('timeline', []):
            if n['type'] == 'pickup' and n.get('order_idx'):
                timeline_nodes[f"pickup_{n['order_idx']}"] = n
            elif n['type'] == 'delivery' and n.get('order_idx'):
                timeline_nodes[f"delivery_{n['order_idx']}"] = n

    waypoints = []
    t_list = timeline_info.get('timeline', []) if timeline_info else []
    depot_out = t_list[0] if t_list else {}
    waypoints.append((depot_lat, depot_lng,
                      f'🏭 仓库 · 出发\n'
                      f'出发时间: {depot_out.get("start_time", "08:00")}\n'
                      f'总里程: ~{timeline_info.get("total_distance_km", "--")} km\n'
                      f'订单数: {len(orders)} 单'))

    for idx, order in enumerate(orders):
        p_node = timeline_nodes.get(f'pickup_{idx+1}', {})
        d_node = timeline_nodes.get(f'delivery_{idx+1}', {})

        risk_flag = ' ⚠️卡点风险' if p_node.get('is_risky') else ''
        slack_min = p_node.get('slack_minutes')
        slack_text = ''
        if slack_min is not None:
            if slack_min >= 0:
                slack_text = f'余裕 {slack_min} 分钟'
            else:
                slack_text = f'超时 {-slack_min} 分钟'

        pickup_desc = (f'📤 第{idx+1}站 · 提货 [{order.order_no}]\n'
                      f'📍 {order.pickup_location}\n'
                      f'到达时间: {p_node.get("arrival_time", "--:--")}\n'
                      f'开始装卸: {p_node.get("start_time", "--:--")}\n'
                      f'离开时间: {p_node.get("end_time", "--:--")}\n'
                      f'时间窗: {order.pickup_window_start} ~ {order.pickup_window_end}\n'
                      f'{slack_text}{risk_flag}\n'
                      f'货重: {order.weight}kg / {order.volume}m³')

        delivery_desc = (f'📥 第{idx+1}站 · 送货 [{order.order_no}]\n'
                        f'� {order.delivery_location}\n'
                        f'到达时间: {d_node.get("arrival_time", "--:--")}\n'
                        f'开始卸货: {d_node.get("start_time", "--:--")}\n'
                        f'离开时间: {d_node.get("end_time", "--:--")}\n'
                        f'货重: {order.weight}kg / {order.volume}m³')

        waypoints.append((order.pickup_lat, order.pickup_lng, pickup_desc))
        waypoints.append((order.delivery_lat, order.delivery_lng, delivery_desc))

    ret_node = t_list[-1] if t_list else {}
    waypoints.append((depot_lat, depot_lng,
                      f'🏭 仓库 · 返回\n'
                      f'回到仓库: {ret_node.get("arrival_time", "--:--")}\n'
                      f'总计用时: ~{timeline_info.get("total_duration_hours", "--")} 小时'))
    return waypoints


def calculate_progress(timeline_info, current_minutes=None):
    """
    根据当前时间计算车辆在途进度
    返回: current_node_idx, current_node, next_node, progress_pct, delay_minutes, status
    """
    timeline = timeline_info.get('timeline', [])
    if not timeline:
        return {
            'status': 'idle',
            'current_node_idx': 0,
            'current_node': None,
            'next_node': None,
            'progress_pct': 0,
            'delay_minutes': 0,
            'completed_stops': 0,
            'total_stops': 0,
        }

    if current_minutes is None:
        from datetime import datetime
        now = datetime.now()
        current_minutes = now.hour * 60 + now.minute

    total_stops = len([n for n in timeline if n['type'] in ('pickup', 'delivery')])

    if current_minutes < parse_time_to_minutes(timeline[0]['start_time']):
        return {
            'status': 'waiting',
            'current_node_idx': 0,
            'current_node': timeline[0],
            'next_node': timeline[1] if len(timeline) > 1 else None,
            'progress_pct': 0,
            'delay_minutes': 0,
            'completed_stops': 0,
            'total_stops': total_stops,
            'next_departure_min': parse_time_to_minutes(timeline[0]['start_time']),
        }

    if current_minutes >= parse_time_to_minutes(timeline[-1]['end_time']):
        completed_stops = total_stops
        return {
            'status': 'finished',
            'current_node_idx': len(timeline) - 1,
            'current_node': timeline[-1],
            'next_node': None,
            'progress_pct': 100,
            'delay_minutes': 0,
            'completed_stops': completed_stops,
            'total_stops': total_stops,
        }

    current_idx = 0
    for i, node in enumerate(timeline):
        node_start = parse_time_to_minutes(node['start_time'])
        node_end = parse_time_to_minutes(node['end_time'])
        if current_minutes < node_end:
            current_idx = i
            break
    else:
        current_idx = len(timeline) - 1

    current_node = timeline[current_idx]
    next_node = timeline[current_idx + 1] if current_idx + 1 < len(timeline) else None

    node_start = parse_time_to_minutes(current_node['start_time'])
    node_end = parse_time_to_minutes(current_node['end_time'])
    node_duration = max(1, node_end - node_start)
    node_progress = min(1, max(0, (current_minutes - node_start) / node_duration))

    completed_stops = 0
    for i in range(current_idx):
        if timeline[i]['type'] in ('pickup', 'delivery'):
            completed_stops += 1
    if current_node['type'] in ('pickup', 'delivery') and node_progress >= 1:
        completed_stops += 1

    total_duration = parse_time_to_minutes(timeline[-1]['end_time']) - parse_time_to_minutes(timeline[0]['start_time'])
    elapsed = current_minutes - parse_time_to_minutes(timeline[0]['start_time'])
    overall_pct = round(min(100, max(0, elapsed / total_duration * 100)), 1) if total_duration > 0 else 0

    delay_minutes = 0
    if current_node['type'] == 'pickup' and current_node.get('slack_minutes') is not None:
        slack = current_node['slack_minutes']
        if slack < 0:
            delay_minutes = abs(slack)

    status = 'in_transit'
    if current_node['type'] == 'pickup':
        status = 'loading' if node_progress > 0.1 else 'in_transit'
    elif current_node['type'] == 'delivery':
        status = 'unloading' if node_progress > 0.1 else 'in_transit'
    elif current_node['type'] == 'depot':
        status = 'waiting'
    elif current_node['type'] == 'depot_return':
        status = 'returning'

    return {
        'status': status,
        'current_node_idx': current_idx,
        'current_node': current_node,
        'next_node': next_node,
        'progress_pct': overall_pct,
        'delay_minutes': delay_minutes,
        'completed_stops': completed_stops,
        'total_stops': total_stops,
        'current_time_min': current_minutes,
        'node_progress_pct': round(node_progress * 100, 1),
    }
