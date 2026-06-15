import urllib.request
import json

def test_api():
    try:
        print("=" * 60)
        print("Testing API endpoints...")
        print("=" * 60)

        r = urllib.request.urlopen('http://127.0.0.1:5000/api/trucks')
        trucks = json.loads(r.read())
        print(f"\n✅ /api/trucks - Trucks: {len(trucks)}")
        for t in trucks:
            print(f"  - {t['name']} ({t['plate_number']}): 载重{t['max_weight']}kg, 容积{t['max_volume']}m³")

        r = urllib.request.urlopen('http://127.0.0.1:5000/api/orders')
        orders = json.loads(r.read())
        print(f"\n✅ /api/orders - Orders: {len(orders)}")

        req = urllib.request.Request(
            'http://127.0.0.1:5000/api/sample-orders',
            method='POST',
            headers={'Content-Type': 'application/json'}
        )
        r = urllib.request.urlopen(req)
        data = json.loads(r.read())
        print(f"\n✅ /api/sample-orders - {data['message']}")

        req = urllib.request.Request(
            'http://127.0.0.1:5000/api/assign',
            method='POST',
            headers={'Content-Type': 'application/json'}
        )
        r = urllib.request.urlopen(req)
        data = json.loads(r.read())
        total_assigned = sum(t['orders_count'] for t in data['trucks'])
        print(f"\n✅ /api/assign - 调度结果: {total_assigned}单已分配, {data['total_unassigned']}单无法分配")
        for t in data['trucks']:
            if t['orders_count'] > 0:
                print(f"  - {t['name']}: {t['orders_count']}单, 里程{t['total_distance']}km, 装载率{t['weight_utilization']}%")

        date = __import__('datetime').date.today().isoformat()
        r = urllib.request.urlopen(f'http://127.0.0.1:5000/api/daily-report?date={date}')
        report = json.loads(r.read())
        print(f"\n✅ /api/daily-report - 运输日报 ({date}):")
        print(f"  - 总订单: {report['total_orders']}")
        print(f"  - 运输吨位: {report['total_weight_tonnes']}t")
        print(f"  - 总里程: {report['total_distance_km']}km")
        print(f"  - 燃油消耗: {report['total_fuel_liters']}L (￥{report['fuel_cost_estimated']})")

        print("\n" + "=" * 60)
        print("🎉 All tests passed! Server is running correctly.")
        print("   Open http://127.0.0.1:5000 in your browser")
        print("=" * 60)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    test_api()
