import requests

BASE = 'http://127.0.0.1:5000'
s = requests.Session()

# 清空现有订单
for o in s.get(f'{BASE}/api/orders').json():
    s.delete(f'{BASE}/api/orders/{o["id"]}')

# 查看卡车
trucks = s.get(f'{BASE}/api/trucks').json()
print(f'卡车数量: {len(trucks)}')
for t in trucks:
    print(f'  {t["name"]}: 载重{t["max_weight"]}kg, 容积{t["max_volume"]}m³, 锁定={t["locked"]}')

# 创建测试订单
payload = {
    'order_no': 'TL-1',
    'pickup_location': '上海闵行', 'pickup_lat': 31.11, 'pickup_lng': 121.38,
    'delivery_location': '苏州工业园', 'delivery_lat': 31.32, 'delivery_lng': 120.62,
    'weight': 500, 'volume': 2,
    'pickup_window_start': '09:00', 'pickup_window_end': '11:00',
}
r = s.post(f'{BASE}/api/orders', json=payload)
print(f'创建订单: {r.status_code}')
if r.status_code != 201:
    print(r.json())

# 运行调度
r = s.post(f'{BASE}/api/assign')
d = r.json()
print(f'调度结果: 未分配={d["total_unassigned"]}')
for o in d.get('unassigned_orders', []):
    print(f'  未分配: {o["order_no"]}')
    reason = o.get('unassigned_reason', '无')
    print(f'    原因: {reason[:300]}')

# 看看卡车详情
for t in d['trucks']:
    if t['orders_count'] > 0:
        print(f'\n卡车 {t["name"]}: {t["orders_count"]}单')
        timeline = t['timeline']
        print(f'  时间轴节点数: {len(timeline)}')
        for n in timeline:
            print(f'    {n["type"]}: {n.get("label", "")} 到达={n.get("arrival_time", "")} 开始={n.get("start_time", "")} 离开={n.get("end_time", "")}')
