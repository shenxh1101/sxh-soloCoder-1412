import requests

BASE = 'http://127.0.0.1:5000'
s = requests.Session()

# 清空订单
for o in s.get(f'{BASE}/api/orders').json():
    s.delete(f'{BASE}/api/orders/{o["id"]}')

# 解锁所有卡车
for t in s.get(f'{BASE}/api/trucks').json():
    s.post(f'{BASE}/api/trucks/{t["id"]}/lock', json={'locked': False})

print('已重置所有状态')
trucks = s.get(f'{BASE}/api/trucks').json()
for t in trucks:
    print(f'  {t["name"]}: 锁定={t["locked"]}')
