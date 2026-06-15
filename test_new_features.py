import requests
import json

BASE = 'http://127.0.0.1:5000'


def test_01_order_zero_weight_volume_tip():
    print("\n=== Test 1: 重量/体积为0的提示 ===")
    payload = {
        'pickup_location': 'A仓', 'pickup_lat': 31.2, 'pickup_lng': 121.5,
        'delivery_location': 'B地', 'delivery_lat': 31.3, 'delivery_lng': 121.6,
        'weight': 0, 'volume': 1,
        'pickup_window_start': '09:00', 'pickup_window_end': '11:00',
    }
    r = requests.post(f'{BASE}/api/orders', json=payload)
    print(f'  weight=0 -> status={r.status_code}, msg={r.json().get("error")}')
    assert r.status_code == 400 and '重量必须大于0' in r.json()['error']

    payload['weight'] = 100
    payload['volume'] = 0
    r = requests.post(f'{BASE}/api/orders', json=payload)
    print(f'  volume=0 -> status={r.status_code}, msg={r.json().get("error")}')
    assert r.status_code == 400 and '体积必须大于0' in r.json()['error']
    print("  PASS")


def test_02_truck_lock_unlock():
    print("\n=== Test 2: 卡车锁定/解锁 ===")
    r = requests.get(f'{BASE}/api/trucks')
    trucks = r.json()
    tid = trucks[0]['id']
    print(f'  卡车 {tid} 当前 locked={trucks[0].get("locked")}')

    r = requests.post(f'{BASE}/api/trucks/{tid}/lock', json={'locked': True})
    d = r.json()
    print(f'  锁定 -> locked={d["locked"]}, msg={d["message"]}')
    assert d['locked'] is True

    r = requests.post(f'{BASE}/api/trucks/{tid}/lock', json={'locked': False})
    d = r.json()
    print(f'  解锁 -> locked={d["locked"]}')
    assert d['locked'] is False

    r = requests.post(f'{BASE}/api/trucks/{tid}/lock', json={'locked': True})
    assert r.json()['locked'] is True
    print("  PASS")


def test_03_create_orders_and_timeline():
    print("\n=== Test 3: 创建订单 + 调度 + 时间轴 ===")
    orders_data = [
        {'order_no': 'T1-1', 'pickup_location': '上海闵行仓', 'pickup_lat': 31.11, 'pickup_lng': 121.38,
         'delivery_location': '苏州工业园', 'delivery_lat': 31.32, 'delivery_lng': 120.62,
         'weight': 800, 'volume': 2.5, 'pickup_window_start': '08:30', 'pickup_window_end': '09:30'},
        {'order_no': 'T1-2', 'pickup_location': '上海浦东点', 'pickup_lat': 31.22, 'pickup_lng': 121.54,
         'delivery_location': '无锡新区', 'delivery_lat': 31.49, 'delivery_lng': 120.31,
         'weight': 1200, 'volume': 3.5, 'pickup_window_start': '09:00', 'pickup_window_end': '10:00'},
        {'order_no': 'T1-3', 'pickup_location': '上海松江', 'pickup_lat': 31.03, 'pickup_lng': 121.22,
         'delivery_location': '常州', 'delivery_lat': 31.77, 'delivery_lng': 119.95,
         'weight': 500, 'volume': 1.5, 'pickup_window_start': '23:00', 'pickup_window_end': '23:59'},
    ]
    order_ids = []
    for o in orders_data:
        r = requests.post(f'{BASE}/api/orders', json=o)
        if r.status_code != 201:
            print(f'  创建失败 {o["order_no"]}: {r.text}')
        else:
            order_ids.append(r.json()['id'])

    r = requests.post(f'{BASE}/api/assign')
    d = r.json()
    print(f'  调度结果: 分配 {sum(t["orders_count"] for t in d["trucks"])} 单, '
          f'未分配 {d["total_unassigned"]}, '
          f'锁定卡车 {d.get("locked_trucks_count",0)}, 锁定订单 {d.get("locked_orders_count",0)}')

    truck_with_orders = [t for t in d['trucks'] if t['orders_count'] > 0][0]
    print(f'  卡车 {truck_with_orders["name"]}:')
    print(f'    time_range = {truck_with_orders.get("time_range")}')
    print(f'    on_time_rate = {truck_with_orders.get("on_time_rate")}%')
    print(f'    risky_orders = {len(truck_with_orders.get("risky_orders",[]))}')
    print(f'    timeline 节点数 = {len(truck_with_orders.get("timeline",[]))}')
    for n in truck_with_orders.get('timeline', [])[:4]:
        print(f'      [{n["type"]}] {n.get("location","")} '
              f'{n.get("arrive","")}→{n.get("start","")}→{n.get("end","")} '
              f'slack={n.get("slack_minutes")} risky={n.get("is_risky")}')

    assert len(truck_with_orders.get('timeline', [])) >= 4
    print("  PASS")
    return d


def test_04_order_lock_and_preserve():
    print("\n=== Test 4: 订单锁定后再次调度应保持不变 ===")
    r = requests.get(f'{BASE}/api/orders')
    assigned = [o for o in r.json() if o['status'] == '已分配']
    if not assigned:
        print('  无已分配订单，跳过')
        return
    o = assigned[0]
    print(f'  锁定订单 {o["order_no"]} (truck={o.get("truck_name")})')
    rl = requests.post(f'{BASE}/api/orders/{o["id"]}/lock', json={'locked': True})
    assert rl.json()['locked'] is True
    locked_truck_id = o['truck_id']

    r = requests.post(f'{BASE}/api/assign')
    d = r.json()
    for t in d['trucks']:
        for oo in t['orders']:
            if oo['id'] == o['id']:
                assert oo['truck_id'] == locked_truck_id, '锁定订单被移动了!'
                print(f'  验证通过: {o["order_no"]} 仍在 {oo["truck_name"]}')
    print("  PASS")


def test_05_daily_report_enhanced():
    print("\n=== Test 5: 增强版日报 ===")
    import datetime
    today = datetime.date.today().isoformat()
    r = requests.get(f'{BASE}/api/daily-report', params={'date': today})
    d = r.json()
    print(f'  日期={d["date"]}')
    print(f'  总单 {d["total_orders"]}, 已分配 {d["total_orders_assigned"]}, '
          f'未分配 {d.get("total_orders_unassigned")}, '
          f'已完成 {d["total_orders_completed"]}')
    print(f'  整体准点率 {d.get("overall_on_time_rate")}%, '
          f'风险订单 {d.get("total_risky_orders")}')
    print(f'  未分配原因分布: {len(d.get("unassigned_reasons",[]))} 类')
    for re in d.get('unassigned_reasons', []):
        print(f'    - {re["reason"]}: {re["count"]} 单')
    print(f'  风险订单明细: {len(d.get("risky_orders",[]))} 条')
    print(f'  未分配明细: {len(d.get("unassigned_orders_detail",[]))} 条')

    for t in d.get('trucks', []):
        if t['orders_count'] > 0:
            print(f'    车 {t["truck_name"]}: 准点率 {t.get("on_time_rate")}% '
                  f'风险{t.get("risky_count")} 时间段{t.get("time_range")} 锁={t.get("locked")}')
            assert 'on_time_rate' in t
    print("  PASS")


def test_06_import_preview_api():
    print("\n=== Test 6: Excel导入预览接口存在性 ===")
    r = requests.post(f'{BASE}/api/orders/import/parse')
    print(f'  parse无文件上传 -> {r.status_code} {r.json().get("error","")[:40]}')
    assert r.status_code in (400, 500)

    r = requests.post(f'{BASE}/api/orders/import/confirm')
    msg = r.json().get('error', '')
    print(f'  confirm无预览会话 -> {r.status_code} {msg[:40]}')
    assert r.status_code == 400 and '预览会话' in msg
    print("  PASS")


if __name__ == '__main__':
    try:
        test_01_order_zero_weight_volume_tip()
        test_02_truck_lock_unlock()
        dispatch_data = test_03_create_orders_and_timeline()
        test_04_order_lock_and_preserve()
        test_05_daily_report_enhanced()
        test_06_import_preview_api()
        print("\n" + "=" * 40)
        print("ALL 6 TESTS PASSED")
    except Exception as e:
        print(f"\nFAIL: {e}")
        import traceback
        traceback.print_exc()
        raise
