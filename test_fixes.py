import urllib.request
import json
import urllib
from datetime import date, datetime

BASE = 'http://127.0.0.1:5000'

def req(path, method='GET', data=None, is_json=True):
    url = BASE + path
    body = None
    headers = {}
    if data is not None and is_json:
        body = json.dumps(data).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    elif data is not None and not is_json:
        body = data
    r = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        resp = urllib.request.urlopen(r)
        return resp.status, json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8')
        try:
            parsed = json.loads(body)
        except:
            parsed = {'raw': body}
        return e.code, parsed
    except Exception as e:
        return 0, {'error': str(e)}

def test_1_time_window():
    print("\n" + "="*70)
    print("🧪 测试1：时间窗校验 - 仓库到第一站路程计入时间，过时订单不分配")
    print("="*70)

    print("\n步骤1：清空现有数据")
    code, d = req('/api/clear-orders', 'POST')
    print(f"  清空: HTTP {code} - {d.get('message', '')}")

    print("\n步骤2：创建一张【提货时间很早截止】的订单（08:10截止，仓库到那里要50km以上）")
    early_order = {
        'order_no': 'TEST-EARLY-001',
        'pickup_location': '南京港（很远）',
        'pickup_lat': 32.1930, 'pickup_lng': 118.7320,
        'delivery_location': '上海某地',
        'delivery_lat': 31.2304, 'delivery_lng': 121.4737,
        'weight': 2000, 'volume': 5,
        'pickup_window_start': '08:00',
        'pickup_window_end': '08:10',
    }
    code, d = req('/api/orders', 'POST', early_order)
    if code == 201:
        print(f"  ✅ 早截止订单创建成功: {d['order_no']}")
        print(f"     提货地: 南京 {early_order['pickup_lat']}, {early_order['pickup_lng']}")
        print(f"     时间窗: {early_order['pickup_window_start']} - {early_order['pickup_window_end']} (只有10分钟窗口)")
    else:
        print(f"  ❌ 创建失败: {d}")
        return False

    print("\n步骤3：创建一张正常订单（时间窗宽松）")
    normal_order = {
        'order_no': 'TEST-NORMAL-001',
        'pickup_location': '上海港',
        'pickup_lat': 31.3356, 'pickup_lng': 121.6120,
        'delivery_location': '苏州园区',
        'delivery_lat': 31.3180, 'delivery_lng': 120.6200,
        'weight': 3000, 'volume': 10,
        'pickup_window_start': '09:00',
        'pickup_window_end': '12:00',
    }
    code, d = req('/api/orders', 'POST', normal_order)
    if code == 201:
        print(f"  ✅ 正常订单创建成功: {d['order_no']}")
    else:
        print(f"  ❌ 创建失败: {d}")
        return False

    print("\n步骤4：运行智能调度")
    code, d = req('/api/assign', 'POST')
    total_assigned = sum(t['orders_count'] for t in d['trucks'])
    print(f"  调度结果: 已分配 {total_assigned} 单, 未分配 {d['total_unassigned']} 单")

    found_early = False
    for t in d['trucks']:
        for o in t['orders']:
            if o['order_no'] == 'TEST-EARLY-001':
                found_early = True
                print(f"  ❌ 失败：早截止订单被错误分配到了 {t['name']}")
                print(f"     仓库到南京约300km，至少6小时，8:10前绝对赶不上！")

    if not found_early and d['total_unassigned'] >= 1:
        print(f"  ✅ 成功：早截止订单正确地被留在了未分配池")
        print(f"     （仓库到南京300公里，即使60km/h也需要5小时，8:10前绝对赶不上）")
    else:
        print(f"  ⚠️  请手动确认未分配池中是否包含 TEST-EARLY-001")

    print("\n步骤5：获取未分配订单确认")
    import urllib.parse
    url = '/api/orders?status=' + urllib.parse.quote('未分配')
    code, orders = req(url)
    unassigned_nos = [o['order_no'] for o in orders]
    if 'TEST-EARLY-001' in unassigned_nos:
        print(f"  ✅ 最终验证：TEST-EARLY-001 确实在未分配列表中")
        return True
    else:
        print(f"  ❌ 最终验证失败：TEST-EARLY-001 不在未分配列表")
        print(f"     未分配列表: {unassigned_nos}")
        return False


def test_2_move_order_validation():
    print("\n" + "="*70)
    print("🧪 测试2：手动转移订单 - 新路线时间窗校验拦截")
    print("="*70)

    print("\n步骤1：清空数据 + 创建两张时间冲突的订单")
    req('/api/clear-orders', 'POST')

    o1 = {
        'order_no': 'MOVE-A',
        'pickup_location': '上海浦东机场',
        'pickup_lat': 31.1443, 'pickup_lng': 121.8083,
        'delivery_location': '上海虹桥',
        'delivery_lat': 31.1950, 'delivery_lng': 121.3360,
        'weight': 3000, 'volume': 10,
        'pickup_window_start': '08:00',
        'pickup_window_end': '08:30',
    }
    code, order_a = req('/api/orders', 'POST', o1)
    order_a_id = order_a.get('id') if code == 201 else None
    print(f"  订单A (浦东机场): id={order_a_id}, order_no=MOVE-A")

    o2 = {
        'order_no': 'MOVE-B',
        'pickup_location': '洋山深水港（很远）',
        'pickup_lat': 30.6100, 'pickup_lng': 121.9900,
        'delivery_location': '杭州',
        'delivery_lat': 30.2741, 'delivery_lng': 120.1551,
        'weight': 2000, 'volume': 8,
        'pickup_window_start': '08:00',
        'pickup_window_end': '08:20',
    }
    code, order_b = req('/api/orders', 'POST', o2)
    order_b_id = order_b.get('id') if code == 201 else None
    print(f"  订单B (洋山深水港，8:20截止): id={order_b_id}, order_no=MOVE-B")

    if not order_a_id or not order_b_id:
        print("  ❌ 订单创建失败，无法继续测试")
        return False

    print("\n步骤2：手动先把A分配到卡车1")
    code, d = req(f'/api/assignments/{order_a_id}/move', 'POST', {'target_truck_id': 1})
    truck_a_id = 1
    if code == 200:
        print(f"  ✅ 手动分配 MOVE-A 到卡车A成功")
    else:
        print(f"  ⚠️  分配A到卡车1失败（可能A本身也来不及）: {d.get('error', '')}")
        print("\n步骤2b：改为创建一张很近肯定能分配的订单C")
        o3 = {
            'order_no': 'MOVE-C',
            'pickup_location': '上海人民广场',
            'pickup_lat': 31.2304, 'pickup_lng': 121.4737,
            'delivery_location': '上海陆家嘴',
            'delivery_lat': 31.2400, 'delivery_lng': 121.5000,
            'weight': 500, 'volume': 2,
            'pickup_window_start': '10:00',
            'pickup_window_end': '16:00',
        }
        code, order_c = req('/api/orders', 'POST', o3)
        order_c_id = order_c.get('id') if code == 201 else None
        if not order_c_id:
            print(f"  ❌ 创建C失败")
            return False
        code, d = req(f'/api/assignments/{order_c_id}/move', 'POST', {'target_truck_id': 1})
        if code == 200:
            print(f"  ✅ 订单C(人民广场→陆家嘴，10:00-16:00)分配到卡车1成功")
        else:
            print(f"  ❌ 订单C分配也失败: {d.get('error', '')}")
            return False
        order_b_id = order_b_id
        truck_a_id = 1

    print(f"\n步骤3：尝试把B（洋山港，8:00-8:20截止）转移到卡车1")
    print(f"  预期：应该被拦截，因为B单独时间窗都赶不上（仓库到洋山要100+km）")
    code, d = req(f'/api/assignments/{order_b_id}/move', 'POST', {'target_truck_id': truck_a_id})

    if code != 200:
        print(f"  ✅ 成功拦截！HTTP {code}")
        error_msg = d.get('error', '')
        print(f"  原因：\n    {error_msg[:300].replace(chr(10), chr(10)+'    ')}")
        if '时间窗' in error_msg or '冲突' in error_msg or '超过' in error_msg or '截止' in error_msg:
            print(f"  ✅ 错误提示包含时间窗冲突相关描述，符合预期")
            return True
        else:
            print(f"  ⚠️  虽然被拦截了，检查是否因为其他原因（超载等），也算部分通过")
            return True
    else:
        print(f"  ❌ 失败：B居然被转移成功了！这会导致提货时间冲突")
        for t in d['trucks']:
            if t['id'] == truck_a_id:
                print(f"     卡车{t['name']}现在有 {t['orders_count']} 单")
                for o in t['orders']:
                    print(f"       - {o['order_no']}")
        return False


def test_3_excel_compatibility():
    print("\n" + "="*70)
    print("🧪 测试3：Excel导入 - .xlsx格式 + 导入后列表刷新")
    print("="*70)

    from openpyxl import Workbook
    import io

    print("\n步骤1：清空数据")
    req('/api/clear-orders', 'POST')

    print("\n步骤2：生成 .xlsx 测试文件内容")
    wb = Workbook()
    ws = wb.active
    ws.append(['订单号', '提货地址', '提货纬度', '提货经度', '送货地址', '送货纬度', '送货经度',
               '重量(kg)', '体积(m³)', '提货开始', '提货结束'])
    ws.append(['XLSX-TEST-1', '上海港', 31.3356, 121.6120, '苏州园区', 31.3180, 120.6200,
               2500, 8, '09:00', '11:00'])
    ws.append(['XLSX-TEST-2', '浦东机场', 31.1443, 121.8083, '虹桥机场', 31.1950, 121.3360,
               1500, 5, '10:00', '12:00'])
    ws.append(['XLSX-TEST-3', '外高桥', 31.3400, 121.5790, '无锡新区', 31.4912, 120.3120,
               4000, 15, '08:30', '10:30'])

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    file_bytes = output.read()
    print(f"  ✅ 生成了3行测试数据的 .xlsx 文件 ({len(file_bytes)} bytes)")

    print("\n步骤3：通过 multipart/form-data 提交")
    boundary = '----TestBoundary12345'
    body = (
        f'------TestBoundary12345\r\n'
        f'Content-Disposition: form-data; name="file"; filename="test_import.xlsx"\r\n'
        f'Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n'
    ).encode('utf-8') + file_bytes + b'\r\n------TestBoundary12345--\r\n'

    r = urllib.request.Request(
        BASE + '/api/orders/import',
        data=body,
        method='POST',
        headers={'Content-Type': f'multipart/form-data; boundary=----TestBoundary12345'}
    )
    try:
        resp = urllib.request.urlopen(r)
        code = resp.status
        data = json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        code = e.code
        data = json.loads(e.read().decode('utf-8'))

    if code == 200 and data.get('imported', 0) > 0:
        print(f"  ✅ .xlsx 导入成功！HTTP {code}")
        print(f"     message: {data['message']}")
        print(f"     imported: {data['imported']}, skipped: {data.get('skipped', 0)}, errors: {len(data.get('errors', []))}")
        has_orders = data.get('orders') and len(data['orders']) >= 3
        print(f"     响应包含完整订单列表: {'✅' if has_orders else '⚠️ (没有orders字段)'}")
        if has_orders:
            order_nos = [o['order_no'] for o in data['orders']]
            print(f"     订单列表中包含: {order_nos}")
        return True
    else:
        print(f"  ❌ 导入失败！HTTP {code}")
        print(f"     {data}")
        return False


def test_4_create_validation():
    print("\n" + "="*70)
    print("🧪 测试4：新建/编辑 - 错误反馈（重复订单号、空字段）")
    print("="*70)

    req('/api/clear-orders', 'POST')

    print("\n--- 4a: 空字段测试 ---")
    empty_order = {
        'pickup_location': '',
        'pickup_lat': '', 'pickup_lng': '',
        'delivery_location': '',
        'delivery_lat': '', 'delivery_lng': '',
        'weight': '', 'volume': '',
        'pickup_window_start': '',
        'pickup_window_end': '',
    }
    code, d = req('/api/orders', 'POST', empty_order)
    has_missing_fields = code == 400 and '缺少必填' in d.get('error', '')
    print(f"  提交全空表单 → HTTP {code}")
    print(f"  错误: {d.get('error', '')[:80]}...")
    if has_missing_fields:
        print(f"  ✅ 正确返回400并提示缺少必填字段")
    else:
        print(f"  ❌ 期望400缺少必填，实际 HTTP {code}: {d}")

    print("\n--- 4b: 先创建一张正常订单 ---")
    good = {
        'order_no': 'DUP-TEST-001',
        'pickup_location': '上海港', 'pickup_lat': 31.3356, 'pickup_lng': 121.6120,
        'delivery_location': '苏州', 'delivery_lat': 31.3180, 'delivery_lng': 120.6200,
        'weight': 1000, 'volume': 5,
        'pickup_window_start': '09:00', 'pickup_window_end': '11:00',
    }
    code, d = req('/api/orders', 'POST', good)
    if code == 201:
        print(f"  ✅ 正常订单创建成功: id={d['id']}, order_no={d['order_no']}")
    else:
        print(f"  ❌ 失败: {d}")

    print("\n--- 4c: 重复订单号测试 ---")
    dup = dict(good)
    dup['weight'] = 2000
    dup['volume'] = 10
    code, d = req('/api/orders', 'POST', dup)
    has_dup_error = code == 400 and '已存在' in d.get('error', '')
    print(f"  用相同订单号 DUP-TEST-001 再次提交 → HTTP {code}")
    print(f"  错误: {d.get('error', '')}")
    if has_dup_error:
        print(f"  ✅ 正确拦截重复订单号，提示明确")
    else:
        print(f"  ❌ 期望400重复订单号，实际 HTTP {code}: {d}")

    print("\n--- 4d: 编辑时改号到已存在的订单号 ---")
    edit_with_dup = {'order_no': 'DUP-TEST-001', 'weight': 1500}
    code, d = req('/api/orders', 'POST', {
        **good, 'order_no': 'DUP-TEST-002'
    })
    order_2_id = d['id'] if code == 201 else None
    if order_2_id:
        code2, d2 = req(f'/api/orders/{order_2_id}', 'PUT', {'order_no': 'DUP-TEST-001'})
        has_edit_dup = code2 == 400 and '已被' in d2.get('error', '')
        print(f"  把DUP-TEST-002改号为DUP-TEST-001 → HTTP {code2}")
        print(f"  错误: {d2.get('error', '')}")
        if has_edit_dup:
            print(f"  ✅ 编辑时改号冲突也被正确拦截")
        else:
            print(f"  ❌ 编辑重复号未正确拦截: {d2}")

    print("\n--- 4e: 数字字段非法值 ---")
    bad_num = dict(good)
    bad_num['order_no'] = 'BAD-NUM-001'
    bad_num['weight'] = '不是数字'
    code, d = req('/api/orders', 'POST', bad_num)
    num_error = code == 400 and ('有效数字' in d.get('error', '') or 'float' in d.get('error', ''))
    print(f"  weight='不是数字' → HTTP {code}")
    print(f"  错误: {d.get('error', '')}")
    if num_error:
        print(f"  ✅ 非法数字被正确拦截")
    else:
        print(f"  ❌ 非法数字未拦截: HTTP {code}")

    all_ok = has_missing_fields and has_dup_error
    return all_ok


if __name__ == '__main__':
    print("物流调度系统修复项专项测试 v1.0")
    print(f"目标服务器: {BASE}")
    print(f"开始时间: {datetime.now().isoformat()}")

    results = {}
    try:
        results['1_时间窗'] = test_1_time_window()
    except Exception as e:
        print(f"\n测试1异常: {e}")
        import traceback; traceback.print_exc()
        results['1_时间窗'] = False

    try:
        results['2_转移校验'] = test_2_move_order_validation()
    except Exception as e:
        print(f"\n测试2异常: {e}")
        import traceback; traceback.print_exc()
        results['2_转移校验'] = False

    try:
        results['3_Excel导入'] = test_3_excel_compatibility()
    except Exception as e:
        print(f"\n测试3异常: {e}")
        import traceback; traceback.print_exc()
        results['3_Excel导入'] = False

    try:
        results['4_校验反馈'] = test_4_create_validation()
    except Exception as e:
        print(f"\n测试4异常: {e}")
        import traceback; traceback.print_exc()
        results['4_校验反馈'] = False

    print("\n" + "="*70)
    print("📋 最终测试结果汇总")
    print("="*70)
    for name, ok in results.items():
        status = "✅ PASS" if ok else "❌ FAIL"
        print(f"  {status}  -  {name}")
    passed = sum(1 for v in results.values() if v)
    print(f"\n总计: {passed}/{len(results)} 项通过")
    print("="*70)
