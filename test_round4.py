"""
第四轮迭代专项测试
1. 锁定的未分配订单保留
2. 锁车锁单彻底收口（移动/优化拦截）
3. 在途进度计算
4. 日报未分配归堆 + 车辆风险展开
"""

import requests
import json

BASE_URL = 'http://127.0.0.1:5000'


def clear_all():
    r = requests.post(f'{BASE_URL}/api/clear-orders')
    assert r.status_code == 200, f"清空失败: {r.text}"
    print("  清空数据成功")


def create_sample_orders():
    orders = [
        {'order_no': 'TEST-01', 'pickup_location': '上海闵行', 'pickup_lat': 31.1122, 'pickup_lng': 121.3819,
         'delivery_location': '上海浦东', 'delivery_lat': 31.2230, 'delivery_lng': 121.5460,
         'weight': 500, 'volume': 2.0, 'pickup_window_start': '09:00', 'pickup_window_end': '11:00'},
        {'order_no': 'TEST-02', 'pickup_location': '上海徐汇', 'pickup_lat': 31.1887, 'pickup_lng': 121.4381,
         'delivery_location': '上海宝山', 'delivery_lat': 31.4067, 'delivery_lng': 121.4852,
         'weight': 600, 'volume': 3.0, 'pickup_window_start': '10:00', 'pickup_window_end': '12:00'},
        {'order_no': 'TEST-03', 'pickup_location': '上海静安', 'pickup_lat': 31.2295, 'pickup_lng': 121.4482,
         'delivery_location': '上海松江', 'delivery_lat': 31.0315, 'delivery_lng': 121.2226,
         'weight': 400, 'volume': 1.5, 'pickup_window_start': '08:30', 'pickup_window_end': '10:30'},
        {'order_no': 'TEST-04', 'pickup_location': '南京鼓楼', 'pickup_lat': 32.1111, 'pickup_lng': 118.7611,
         'delivery_location': '南京建邺', 'delivery_lat': 32.0720, 'delivery_lng': 118.7370,
         'weight': 300, 'volume': 1.0, 'pickup_window_start': '14:00', 'pickup_window_end': '16:00'},
        {'order_no': 'LK-UNASSIGNED-01', 'pickup_location': '上海杨浦', 'pickup_lat': 31.2596, 'pickup_lng': 121.5230,
         'delivery_location': '上海普陀', 'delivery_lat': 31.2325, 'delivery_lng': 121.3967,
         'weight': 400, 'volume': 2.0, 'pickup_window_start': '08:00', 'pickup_window_end': '20:00'},
    ]
    for o in orders:
        r = requests.post(f'{BASE_URL}/api/orders', json=o)
        assert r.status_code == 201, f"创建订单失败: {r.text}"
    print(f"  创建了 {len(orders)} 张订单")
    return orders


def test1_locked_unassigned_preserved():
    """测试1：锁定的未分配订单，智能调度后仍在未分配池"""
    print("\n=== Test 1: 锁定的未分配订单保留 ===")
    clear_all()
    create_sample_orders()

    r = requests.get(f'{BASE_URL}/api/orders')
    all_orders = r.json()
    unassigned_lock_order = [o for o in all_orders if o['order_no'] == 'LK-UNASSIGNED-01'][0]

    r = requests.post(f'{BASE_URL}/api/orders/{unassigned_lock_order["id"]}/lock', json={'locked': True})
    assert r.status_code == 200, f"锁定订单失败: {r.text}"
    print(f"  锁定订单: LK-UNASSIGNED-01")

    r = requests.post(f'{BASE_URL}/api/assign')
    assert r.status_code == 200, f"调度失败: {r.text}"
    data = r.json()
    unassigned = data['unassigned_orders']

    unassigned_nos = [o['order_no'] for o in unassigned]
    print(f"  调度后未分配订单: {unassigned_nos}")
    print(f"  未分配总数: {data['total_unassigned']}")
    print(f"  锁定未分配数: {data.get('locked_unassigned_count', 'N/A')}")

    assert 'LK-UNASSIGNED-01' in unassigned_nos, "锁定的未分配订单应该保留在未分配池"

    lock_order_in_unassigned = [o for o in unassigned if o['order_no'] == 'LK-UNASSIGNED-01'][0]
    assert lock_order_in_unassigned['status'] == '未分配', "锁定未分配订单状态应为未分配"
    assert lock_order_in_unassigned['locked'] == True, "锁定未分配订单 locked 应为 true"
    print(f"  锁定订单状态: {lock_order_in_unassigned['status']}, locked: {lock_order_in_unassigned['locked']}")

    print("  PASS")
    return True


def test2_lock_interception():
    """测试2：锁车锁单彻底收口 - 移动和优化都被拦截"""
    print("\n=== Test 2: 锁定拦截 - 移动/优化都被拦住 ===")
    clear_all()
    create_sample_orders()

    r = requests.post(f'{BASE_URL}/api/assign')
    data = r.json()
    trucks_with_orders = [t for t in data['trucks'] if t['orders']]
    assert len(trucks_with_orders) >= 2, "需要至少2辆有订单的卡车"
    truck_a = trucks_with_orders[0]
    truck_b = trucks_with_orders[1]
    first_order = truck_a['orders'][0]
    print(f"  初始: {truck_a['name']}有 {len(truck_a['orders'])} 单, 第一张: {first_order['order_no']}")

    r = requests.post(f'{BASE_URL}/api/orders/{first_order["id"]}/lock', json={'locked': True})
    assert r.status_code == 200
    print(f"  锁定订单: {first_order['order_no']}")

    r = requests.post(f'{BASE_URL}/api/assignments/{first_order["id"]}/move',
                      json={'target_truck_id': None})
    assert r.status_code == 400, f"锁定订单应该不能移除，但是返回了 {r.status_code}"
    print(f"  移除锁定订单 -> 拦截成功: {r.json()['error'][:30]}...")

    truck_b = trucks_with_orders[1]
    second_order = truck_b['orders'][0] if truck_b['orders'] else None
    if second_order:
        r = requests.post(f'{BASE_URL}/api/trucks/{truck_a["id"]}/lock', json={'locked': True})
        assert r.status_code == 200
        print(f"  锁定卡车: {truck_a['name']}")

        r = requests.post(f'{BASE_URL}/api/assignments/{second_order["id"]}/move',
                          json={'target_truck_id': truck_a['id']})
        assert r.status_code == 400, f"往锁定卡车加单应该被拦，但是返回了 {r.status_code}"
        print(f"  往锁定卡车加单 -> 拦截成功: {r.json()['error'][:30]}...")

    r = requests.post(f'{BASE_URL}/api/trucks/{truck_a["id"]}/lock', json={'locked': False})
    r = requests.post(f'{BASE_URL}/api/orders/{first_order["id"]}/lock', json={'locked': False})

    r = requests.post(f'{BASE_URL}/api/reoptimize/{truck_a["id"]}')
    assert r.status_code == 200, "未锁定时优化应该成功"
    print(f"  解锁后优化路线 -> 成功")

    r = requests.post(f'{BASE_URL}/api/orders/{first_order["id"]}/lock', json={'locked': True})
    r = requests.post(f'{BASE_URL}/api/reoptimize/{truck_a["id"]}')
    assert r.status_code == 400, f"包含锁定订单时优化应该被拦，但是返回了 {r.status_code}"
    print(f"  包含锁定订单时优化 -> 拦截成功: {r.json()['error'][:30]}...")

    r = requests.post(f'{BASE_URL}/api/trucks/{truck_a["id"]}/lock', json={'locked': True})
    r = requests.post(f'{BASE_URL}/api/reoptimize/{truck_a["id"]}')
    assert r.status_code == 400, f"锁定卡车优化应该被拦，但是返回了 {r.status_code}"
    print(f"  锁定卡车时优化 -> 拦截成功: {r.json()['error'][:30]}...")

    print("  PASS")
    return True


def test3_progress_calculation():
    """测试3：在途进度计算"""
    print("\n=== Test 3: 在途进度计算 ===")
    clear_all()
    create_sample_orders()

    r = requests.post(f'{BASE_URL}/api/assign')
    data = r.json()

    for truck in data['trucks']:
        if not truck['orders']:
            continue
        p = truck.get('progress', {})
        print(f"  {truck['name']}: status={p.get('status')}, "
              f"progress={p.get('progress_pct')}%, "
              f"stops={p.get('completed_stops')}/{p.get('total_stops')}, "
              f"delay={p.get('delay_minutes')}min")

        assert 'status' in p, "进度数据应有 status 字段"
        assert 'progress_pct' in p, "进度数据应有 progress_pct 字段"
        assert 'completed_stops' in p, "进度数据应有 completed_stops 字段"
        assert 'total_stops' in p, "进度数据应有 total_stops 字段"

    print("  PASS")
    return True


def test4_daily_report_enhanced():
    """测试4：增强版日报 - 未分配归堆和车辆风险明细"""
    print("\n=== Test 4: 增强版日报 ===")
    clear_all()
    create_sample_orders()

    r = requests.post(f'{BASE_URL}/api/assign')

    r = requests.get(f'{BASE_URL}/api/daily-report')
    assert r.status_code == 200
    data = r.json()

    print(f"  总单: {data['total_orders']}, 已分配: {data['total_orders_assigned']}, "
          f"未分配: {data['total_orders_unassigned']}, 已完成: {data['total_orders_completed']}")
    print(f"  风险订单: {data['total_risky_orders']}")
    print(f"  未分配原因分类: {len(data['unassigned_reasons'])} 类")
    for item in data['unassigned_reasons']:
        print(f"    - {item['reason']}: {item['count']} 单")

    print(f"  未分配明细: {len(data['unassigned_orders_detail'])} 条")
    for o in data['unassigned_orders_detail'][:3]:
        print(f"    - {o['order_no']}: {o.get('reason', 'N/A')[:30]}...")

    print(f"  车辆明细: {len(data['trucks'])} 辆")
    for t in data['trucks']:
        print(f"    车 {t['name']}: 准点率{t['on_time_rate']}% 风险{t['risky_orders_count']} "
              f"订单数{t['orders_count']}")

    for t in data['trucks']:
        assert 'on_time_rate' in t
        assert 'risky_orders_count' in t
        assert 'orders_count' in t

    print("  PASS")
    return True


if __name__ == '__main__':
    results = []
    try:
        results.append(("锁定未分配订单保留", test1_locked_unassigned_preserved()))
    except Exception as e:
        print(f"  FAIL: {e}")
        import traceback
        traceback.print_exc()
        results.append(("锁定未分配订单保留", False))

    try:
        results.append(("锁定拦截收口", test2_lock_interception()))
    except Exception as e:
        print(f"  FAIL: {e}")
        import traceback
        traceback.print_exc()
        results.append(("锁定拦截收口", False))

    try:
        results.append(("在途进度计算", test3_progress_calculation()))
    except Exception as e:
        print(f"  FAIL: {e}")
        import traceback
        traceback.print_exc()
        results.append(("在途进度计算", False))

    try:
        results.append(("增强版日报", test4_daily_report_enhanced()))
    except Exception as e:
        print(f"  FAIL: {e}")
        import traceback
        traceback.print_exc()
        results.append(("增强版日报", False))

    print("\n" + "=" * 50)
    passed = sum(1 for _, ok in results if ok)
    total = len(results)
    print(f"{'ALL TESTS PASSED' if passed == total else f'{passed}/{total} PASSED'} {'✓' if passed == total else '✗'}")
    for name, ok in results:
        print(f"  {'✓' if ok else '✗'} {name}")
