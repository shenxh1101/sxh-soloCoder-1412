import requests
import json
import datetime

BASE = 'http://127.0.0.1:5000'
s = requests.Session()
requests = s


def reset_state():
    r = requests.get(f'{BASE}/api/orders')
    for o in r.json():
        requests.delete(f'{BASE}/api/orders/{o["id"]}')
    for t in requests.get(f'{BASE}/api/trucks').json():
        requests.post(f'{BASE}/api/trucks/{t["id"]}/lock', json={'locked': False})


def test_timeline_detail():
    print("\n=== Test 1: 时间轴三时间 + 仓库明确标签 ===")
    payload = {
        'order_no': 'TL-1',
        'pickup_location': '上海闵行', 'pickup_lat': 31.11, 'pickup_lng': 121.38,
        'delivery_location': '苏州工业园', 'delivery_lat': 31.32, 'delivery_lng': 120.62,
        'weight': 500, 'volume': 2,
        'pickup_window_start': '09:00', 'pickup_window_end': '11:00',
    }
    r = requests.post(f'{BASE}/api/orders', json=payload)
    assert r.status_code == 201

    r = requests.post(f'{BASE}/api/assign')
    d = r.json()
    assert d['total_unassigned'] == 0

    truck = [t for t in d['trucks'] if t['orders_count'] > 0][0]
    timeline = truck['timeline']
    print(f'  卡车: {truck["name"]}, 节点数: {len(timeline)}')

    assert len(timeline) >= 4, f'至少4个节点（出仓/提货/送货/回仓），实际{len(timeline)}'

    first = timeline[0]
    assert first['type'] == 'depot', f'第一个节点应是仓库出发，实际{first["type"]}'
    assert 'start_time' in first and 'arrival_time' in first and 'end_time' in first
    print(f'  仓库出发: {first["label"]} {first["start_time"]}')

    pickup_nodes = [n for n in timeline if n['type'] == 'pickup']
    assert len(pickup_nodes) >= 1
    p = pickup_nodes[0]
    assert 'window_start' in p and 'window_end' in p
    assert 'slack_minutes' in p
    assert 'arrival_time' in p and 'start_time' in p and 'end_time' in p
    print(f'  提货: {p["location"]} 到达{p["arrival_time"]} 开始{p["start_time"]} 离开{p["end_time"]} 时间窗 {p["window_start"]}-{p["window_end"]} 余裕{p["slack_minutes"]}分')

    delivery_nodes = [n for n in timeline if n['type'] == 'delivery']
    assert len(delivery_nodes) >= 1

    last = timeline[-1]
    assert last['type'] == 'depot_return', f'最后一个节点应是返回仓库，实际{last["type"]}'
    print(f'  返回仓库: {last["label"]} {last["arrival_time"]}')

    print(f'  准点率: {truck["on_time_rate"]}%')
    print(f'  时间范围: {truck["time_range"]}')
    print("  PASS")
    return truck


def test_lock_preserves_order():
    print("\n=== Test 2: 锁定订单重调度后仍在原车 ===")
    reset_state()

    for i in range(5):
        payload = {
            'order_no': f'LK-{i+1:02d}',
            'pickup_location': f'提货点{i+1}', 'pickup_lat': 31.0 + i*0.05, 'pickup_lng': 121.0 + i*0.08,
            'delivery_location': f'送货点{i+1}', 'delivery_lat': 31.2 + i*0.04, 'delivery_lng': 120.5 + i*0.07,
            'weight': 300 + i*50, 'volume': 1 + i*0.3,
            'pickup_window_start': '08:30', 'pickup_window_end': '18:00',
        }
        requests.post(f'{BASE}/api/orders', json=payload)

    r = requests.post(f'{BASE}/api/assign')
    d = r.json()
    print(f'  初始调度: {sum(t["orders_count"] for t in d["trucks"])} 单分配')

    first_truck = [t for t in d['trucks'] if t['orders_count'] > 0][0]
    order_to_lock = first_truck['orders'][0]
    order_id = order_to_lock['id']
    original_truck_id = first_truck['id']
    original_sequence = order_to_lock['sequence']
    print(f'  锁定订单: {order_to_lock["order_no"]} (原属 {first_truck["name"]}, 第{original_sequence}位)')

    r = requests.post(f'{BASE}/api/orders/{order_id}/lock', json={'locked': True})
    assert r.json()['locked'] is True

    r = requests.post(f'{BASE}/api/assign')
    d = r.json()
    print(f'  重调度后: {sum(t["orders_count"] for t in d["trucks"])} 单分配, '
          f'锁定车 {d.get("locked_trucks_count")}, 锁定单 {d.get("locked_orders_count")}')

    found = False
    for t in d['trucks']:
        for o in t['orders']:
            if o['id'] == order_id:
                found = True
                assert t['id'] == original_truck_id, f'锁定订单被移动了! 原卡车{original_truck_id}, 现卡车{t["id"]}'
                print(f'  验证通过: {o["order_no"]} 仍在 {t["name"]}, 位置 {o["sequence"]}')
    assert found, '锁定的订单找不到了!'

    print("  PASS")


def test_daily_report_enhanced():
    print("\n=== Test 3: 增强版日报完整字段 ===")
    today = datetime.date.today().isoformat()
    r = requests.get(f'{BASE}/api/daily-report', params={'date': today})
    d = r.json()

    kpis = ['total_orders', 'total_orders_assigned', 'total_orders_unassigned',
            'total_orders_completed', 'total_distance_km', 'total_fuel_liters',
            'overall_on_time_rate', 'total_risky_orders']
    for k in kpis:
        assert k in d, f'缺少KPI字段: {k}'
    print(f'  总单: {d["total_orders"]}, 已分配: {d["total_orders_assigned"]}, '
          f'未分配: {d["total_orders_unassigned"]}, 已完成: {d["total_orders_completed"]}')
    print(f'  总里程: {d["total_distance_km"]} km, 总油耗: {d["total_fuel_liters"]} L')
    print(f'  整体准点率: {d["overall_on_time_rate"]}%, 风险订单: {d["total_risky_orders"]}')

    assert 'unassigned_reasons' in d
    print(f'  未分配原因分类: {len(d["unassigned_reasons"])} 类')

    assert 'risky_orders' in d
    if d['risky_orders']:
        r0 = d['risky_orders'][0]
        required_risk_fields = ['order_no', 'location', 'arrival_time', 'window_end',
                                'slack_minutes', 'truck_name', 'truck_id']
        for f in required_risk_fields:
            assert f in r0, f'风险订单缺少字段: {f}'
        print(f'  风险订单样例: {r0["order_no"]} @ {r0["truck_name"]} '
              f'到达{r0["arrival_time"]} 截止{r0["window_end"]} 余裕{r0["slack_minutes"]}分')

    assert 'unassigned_orders_detail' in d
    if d['unassigned_orders_detail']:
        u0 = d['unassigned_orders_detail'][0]
        assert 'order_no' in u0 and 'reason' in u0
        print(f'  未分配样例: {u0["order_no"]} - {u0["reason"][:30]}...')

    for t in d['trucks']:
        if t['orders_count'] > 0:
            assert 'on_time_rate' in t
            assert 'risky_count' in t
            assert 'time_range' in t
            assert 'locked' in t
            print(f'    车 {t["truck_name"]}: 准点率{t["on_time_rate"]}% '
                  f'风险{t["risky_count"]} 时间段{t["time_range"]}')

    print("  PASS")


def test_import_selected_rows():
    print("\n=== Test 4: 导入预览 - 选择部分行导入 ===")
    from openpyxl import Workbook
    from io import BytesIO

    wb = Workbook()
    ws = wb.active
    headers = ['订单号', '提货地址', '提货纬度', '提货经度', '送货地址', '送货纬度', '送货经度',
               '重量(kg)', '体积(m\u00b3)', '提货开始', '提货结束']
    ws.append(headers)
    for i in range(5):
        ws.append([
            f'IMP-{i+1:02d}',
            f'提货点{i+1}',
            31.0 + i * 0.05,
            121.0 + i * 0.08,
            f'送货点{i+1}',
            31.2 + i * 0.04,
            120.5 + i * 0.07,
            200 + i * 50,
            1 + i * 0.2,
            '09:00',
            '17:00',
        ])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    r = requests.post(f'{BASE}/api/orders/import/parse', files={'file': ('test.xlsx', buf, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    d = r.json()
    assert 'parsed_count' in d
    assert d['parsed_count'] == 5, f'应解析到5条，实际{d["parsed_count"]}'
    print(f'  解析成功: {d["parsed_count"]} 条可导入')

    selected = [0, 2, 4]
    r = requests.post(f'{BASE}/api/orders/import/confirm', json={'selected_indices': selected})
    d = r.json()
    assert d['imported'] == 3, f'应导入3条，实际{d["imported"]}'
    print(f'  选择索引 {selected} -> 成功导入 {d["imported"]} 条')

    r = requests.get(f'{BASE}/api/orders')
    imp_orders = [o for o in r.json() if o['order_no'].startswith('IMP-')]
    imported_nos = sorted([o['order_no'] for o in imp_orders])
    expected = ['IMP-01', 'IMP-03', 'IMP-05']
    assert imported_nos == expected, f'期望 {expected}，实际 {imported_nos}'
    print(f'  验证: 数据库中实际存在 {len(imp_orders)} 条 IMP 订单: {imported_nos}')

    print("  PASS")


def test_lock_truck_preserves_order():
    print("\n=== Test 5: 锁定卡车重调度后顺序不变 ===")
    reset_state()

    orders = [
        {'order_no': 'TRK-A1', 'pickup_location': '点A', 'pickup_lat': 31.1, 'pickup_lng': 121.4,
         'delivery_location': '送A', 'delivery_lat': 31.3, 'delivery_lng': 121.0,
         'weight': 500, 'volume': 2, 'pickup_window_start': '08:00', 'pickup_window_end': '20:00'},
        {'order_no': 'TRK-A2', 'pickup_location': '点B', 'pickup_lat': 31.2, 'pickup_lng': 121.5,
         'delivery_location': '送B', 'delivery_lat': 31.4, 'delivery_lng': 120.8,
         'weight': 600, 'volume': 3, 'pickup_window_start': '08:00', 'pickup_window_end': '20:00'},
    ]
    for o in orders:
        requests.post(f'{BASE}/api/orders', json=o)

    r = requests.post(f'{BASE}/api/assign')
    d = r.json()
    truck = [t for t in d['trucks'] if t['orders_count'] > 0][0]
    original_seq = [o['order_no'] for o in truck['orders']]
    print(f'  初始: {truck["name"]} 顺序 {original_seq}')

    r = requests.post(f'{BASE}/api/trucks/{truck["id"]}/lock', json={'locked': True})
    assert r.json()['locked']

    for i in range(3):
        payload = {
            'order_no': f'EXTRA-{i+1}',
            'pickup_location': f'额外{i+1}', 'pickup_lat': 31.15+i*0.02, 'pickup_lng': 121.2+i*0.03,
            'delivery_location': f'外送{i+1}', 'delivery_lat': 31.25+i*0.02, 'delivery_lng': 120.9+i*0.02,
            'weight': 200, 'volume': 0.5,
            'pickup_window_start': '08:00', 'pickup_window_end': '20:00',
        }
        requests.post(f'{BASE}/api/orders', json=payload)

    r = requests.post(f'{BASE}/api/assign')
    d = r.json()
    truck_after = [t for t in d['trucks'] if t['id'] == truck['id']][0]
    after_seq = [o['order_no'] for o in truck_after['orders']]
    print(f'  重调度后: {truck_after["name"]} 顺序 {after_seq}')
    assert after_seq == original_seq, f'锁定卡车订单顺序变了! 前{original_seq} 后{after_seq}'
    print(f'  验证通过: 锁定卡车 {truck["name"]} 顺序保持不变')

    print("  PASS")


if __name__ == '__main__':
    try:
        test_timeline_detail()
        test_lock_preserves_order()
        test_lock_truck_preserves_order()
        test_daily_report_enhanced()
        test_import_selected_rows()
        print("\n" + "=" * 50)
        print("ALL 5 TESTS PASSED ✓")
    except Exception as e:
        print(f"\nFAIL: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
