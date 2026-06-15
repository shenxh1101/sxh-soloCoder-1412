import os
import uuid
from datetime import datetime, date
from io import BytesIO

from flask import Flask, render_template, request, jsonify, send_file, redirect, url_for
from openpyxl import Workbook, load_workbook
from sqlalchemy.exc import IntegrityError

from models import db, init_db, Truck, Order, Assignment
from routing import (greedy_assign_orders, calculate_total_route_distance,
                     get_route_waypoints, nearest_neighbor_route,
                     check_time_window_with_reason)

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///logistics.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'logistics-secret-key-2024'

db.init_app(app)
init_db(app)

DEPOT_LAT = 31.2304
DEPOT_LNG = 121.4737


def generate_order_no():
    return f"ORD{datetime.now().strftime('%Y%m%d')}{uuid.uuid4().hex[:6].upper()}"


def order_to_dict(order):
    d = {
        'id': order.id,
        'order_no': order.order_no,
        'pickup_location': order.pickup_location,
        'pickup_lat': order.pickup_lat,
        'pickup_lng': order.pickup_lng,
        'delivery_location': order.delivery_location,
        'delivery_lat': order.delivery_lat,
        'delivery_lng': order.delivery_lng,
        'weight': order.weight,
        'volume': order.volume,
        'pickup_window_start': order.pickup_window_start,
        'pickup_window_end': order.pickup_window_end,
        'status': order.status,
        'order_date': order.order_date.isoformat() if order.order_date else None,
    }
    if order.assignment:
        d['truck_id'] = order.assignment.truck_id
        d['truck_name'] = order.assignment.truck.name
        d['sequence'] = order.assignment.sequence
    return d


def truck_to_dict(truck):
    assignments = Assignment.query.filter_by(truck_id=truck.id).order_by(Assignment.sequence).all()
    orders = [a.order for a in assignments]
    total_weight = sum(o.weight for o in orders)
    total_volume = sum(o.volume for o in orders)
    total_distance = calculate_total_route_distance(orders, DEPOT_LAT, DEPOT_LNG)
    waypoints = get_route_waypoints(orders, DEPOT_LAT, DEPOT_LNG)

    return {
        'id': truck.id,
        'name': truck.name,
        'plate_number': truck.plate_number,
        'max_weight': truck.max_weight,
        'max_volume': truck.max_volume,
        'fuel_consumption': truck.fuel_consumption,
        'current_weight': total_weight,
        'current_volume': total_volume,
        'weight_utilization': round((total_weight / truck.max_weight * 100), 1) if truck.max_weight > 0 else 0,
        'volume_utilization': round((total_volume / truck.max_volume * 100), 1) if truck.max_volume > 0 else 0,
        'total_distance': total_distance,
        'fuel_estimated': round(total_distance / 100 * truck.fuel_consumption, 2),
        'orders_count': len(orders),
        'waypoints': waypoints,
        'orders': [order_to_dict(o) for o in orders],
    }


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/trucks', methods=['GET'])
def get_trucks():
    trucks = Truck.query.all()
    return jsonify([truck_to_dict(t) for t in trucks])


@app.route('/api/trucks/<int:truck_id>', methods=['GET'])
def get_truck(truck_id):
    truck = Truck.query.get_or_404(truck_id)
    return jsonify(truck_to_dict(truck))


@app.route('/api/orders', methods=['GET'])
def get_orders():
    status = request.args.get('status')
    query = Order.query
    if status:
        query = query.filter_by(status=status)
    orders = query.order_by(Order.created_at.desc()).all()
    return jsonify([order_to_dict(o) for o in orders])


@app.route('/api/orders/<int:order_id>', methods=['GET'])
def get_order(order_id):
    order = Order.query.get_or_404(order_id)
    return jsonify(order_to_dict(order))


@app.route('/api/orders', methods=['POST'])
def create_order():
    data = request.json or {}
    required = ['pickup_location', 'pickup_lat', 'pickup_lng',
                'delivery_location', 'delivery_lat', 'delivery_lng',
                'weight', 'volume', 'pickup_window_start', 'pickup_window_end']
    missing = []
    for f in required:
        val = data.get(f)
        if val is None or val == '' or val == []:
            missing.append(f)
        elif isinstance(val, str) and not val.strip():
            missing.append(f)
        elif f in ['weight', 'volume']:
            try:
                if float(val) <= 0:
                    missing.append(f + '(必须>0)')
            except (ValueError, TypeError):
                pass
    if missing:
        field_names = {
            'pickup_location': '提货地址', 'pickup_lat': '提货纬度', 'pickup_lng': '提货经度',
            'delivery_location': '送货地址', 'delivery_lat': '送货纬度', 'delivery_lng': '送货经度',
            'weight': '重量', 'volume': '体积',
            'pickup_window_start': '提货开始时间', 'pickup_window_end': '提货结束时间'
        }
        return jsonify({'error': f"缺少必填字段: {', '.join(field_names[f] for f in missing)}"}), 400

    numeric_fields = ['pickup_lat', 'pickup_lng', 'delivery_lat', 'delivery_lng', 'weight', 'volume']
    for f in numeric_fields:
        try:
            float(data[f])
        except (ValueError, TypeError):
            return jsonify({'error': f"字段 {f} 必须是有效数字"}), 400

    if float(data['weight']) <= 0:
        return jsonify({'error': '重量必须大于0'}), 400
    if float(data['volume']) <= 0:
        return jsonify({'error': '体积必须大于0'}), 400

    for f in ['pickup_window_start', 'pickup_window_end']:
        try:
            datetime.strptime(data[f], '%H:%M')
        except ValueError:
            return jsonify({'error': f"时间格式错误，应为 HH:MM 格式（如 08:00）"}), 400

    try:
        order = Order(
            order_no=data.get('order_no') or generate_order_no(),
            pickup_location=data['pickup_location'].strip(),
            pickup_lat=float(data['pickup_lat']),
            pickup_lng=float(data['pickup_lng']),
            delivery_location=data['delivery_location'].strip(),
            delivery_lat=float(data['delivery_lat']),
            delivery_lng=float(data['delivery_lng']),
            weight=float(data['weight']),
            volume=float(data['volume']),
            pickup_window_start=data['pickup_window_start'],
            pickup_window_end=data['pickup_window_end'],
            status='未分配',
            order_date=datetime.strptime(data.get('order_date') or date.today().isoformat(), '%Y-%m-%d').date(),
        )
        db.session.add(order)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': f"订单号 [{data.get('order_no')}] 已存在，请更换订单号"}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'创建失败: {str(e)}'}), 500

    return jsonify(order_to_dict(order)), 201


@app.route('/api/orders/<int:order_id>', methods=['PUT'])
def update_order(order_id):
    order = Order.query.get_or_404(order_id)
    data = request.json or {}

    try:
        if 'order_no' in data and data['order_no']:
            if Order.query.filter(Order.order_no == data['order_no'].strip(), Order.id != order_id).first():
                return jsonify({'error': f"订单号 [{data['order_no']}] 已被其他订单使用"}), 400

        for field in ['pickup_location', 'delivery_location', 'pickup_window_start', 'pickup_window_end', 'order_no']:
            if field in data and data[field] is not None:
                if field in ['pickup_location', 'delivery_location', 'order_no']:
                    setattr(order, field, str(data[field]).strip())
                else:
                    setattr(order, field, data[field])

        numeric_fields = ['pickup_lat', 'pickup_lng', 'delivery_lat', 'delivery_lng', 'weight', 'volume']
        for field in numeric_fields:
            if field in data and data[field] is not None and data[field] != '':
                try:
                    val = float(data[field])
                    if field in ['weight', 'volume'] and val <= 0:
                        return jsonify({'error': f'{field} 必须大于0'}), 400
                    setattr(order, field, val)
                except (ValueError, TypeError):
                    return jsonify({'error': f"字段 {field} 必须是有效数字"}), 400

        for f in ['pickup_window_start', 'pickup_window_end']:
            if f in data and data[f]:
                try:
                    datetime.strptime(data[f], '%H:%M')
                except ValueError:
                    return jsonify({'error': f"时间格式错误，应为 HH:MM 格式"}), 400

        if 'order_date' in data and data['order_date']:
            order.order_date = datetime.strptime(data['order_date'], '%Y-%m-%d').date()

        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': f"订单号更新失败：可能已存在重复订单号"}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'更新失败: {str(e)}'}), 500

    return jsonify(order_to_dict(order))


@app.route('/api/orders/<int:order_id>', methods=['DELETE'])
def delete_order(order_id):
    order = Order.query.get_or_404(order_id)
    if order.assignment:
        db.session.delete(order.assignment)
    db.session.delete(order)
    db.session.commit()
    return jsonify({'message': '订单已删除'})


@app.route('/api/orders/<int:order_id>/status', methods=['PUT'])
def update_order_status(order_id):
    order = Order.query.get_or_404(order_id)
    data = request.json
    new_status = data.get('status')
    if new_status not in ['未分配', '已分配', '已完成']:
        return jsonify({'error': '无效的状态'}), 400
    order.status = new_status
    db.session.commit()
    return jsonify(order_to_dict(order))


@app.route('/api/assign', methods=['POST'])
def run_assignment():
    Assignment.query.delete()

    for order in Order.query.all():
        order.status = '未分配'

    trucks = Truck.query.all()
    unassigned_orders = Order.query.filter_by(status='未分配').all()

    assignments, still_unassigned = greedy_assign_orders(trucks, unassigned_orders)

    for truck_id, orders in assignments.items():
        for seq, order in enumerate(orders, 1):
            assignment = Assignment(
                truck_id=truck_id,
                order_id=order.id,
                sequence=seq,
                total_distance=calculate_total_route_distance(orders, DEPOT_LAT, DEPOT_LNG),
            )
            db.session.add(assignment)
            order.status = '已分配'

    for order in still_unassigned:
        order.status = '未分配'

    db.session.commit()

    result = {
        'trucks': [truck_to_dict(t) for t in trucks],
        'unassigned_orders': [order_to_dict(o) for o in still_unassigned],
        'total_unassigned': len(still_unassigned),
    }
    return jsonify(result)


@app.route('/api/assignments/<int:order_id>/move', methods=['POST'])
def move_order(order_id):
    data = request.json
    target_truck_id = data.get('target_truck_id')
    new_sequence = data.get('sequence')

    order = Order.query.get_or_404(order_id)
    old_assignment = order.assignment

    if not target_truck_id:
        if old_assignment:
            db.session.delete(old_assignment)
        order.status = '未分配'
        db.session.commit()
        trucks = Truck.query.all()
        return jsonify({
            'trucks': [truck_to_dict(t) for t in trucks],
            'order': order_to_dict(order),
        })

    target_truck = Truck.query.get(target_truck_id)
    if not target_truck:
        return jsonify({'error': '卡车不存在'}), 404

    target_assignments = Assignment.query.filter_by(truck_id=target_truck_id).order_by(Assignment.sequence).all()
    target_orders = [a.order for a in target_assignments]

    if old_assignment and old_assignment.truck_id == target_truck_id:
        new_target_orders = target_orders
    else:
        new_target_orders = target_orders + [order]

    total_weight = sum(o.weight for o in new_target_orders)
    total_volume = sum(o.volume for o in new_target_orders)
    if total_weight > target_truck.max_weight:
        overload = total_weight - target_truck.max_weight
        return jsonify({
            'error': f"超出卡车载重限制！\n"
                     f"当前总载重: {total_weight/1000:.2f}t / 上限: {target_truck.max_weight/1000:.2f}t\n"
                     f"超出: {overload/1000:.2f}t ({overload/target_truck.max_weight*100:.1f}%)"
        }), 400
    if total_volume > target_truck.max_volume:
        overvol = total_volume - target_truck.max_volume
        return jsonify({
            'error': f"超出卡车容积限制！\n"
                     f"当前总容积: {total_volume:.2f}m³ / 上限: {target_truck.max_volume:.2f}m³\n"
                     f"超出: {overvol:.2f}m³ ({overvol/target_truck.max_volume*100:.1f}%)"
        }), 400

    if new_sequence is not None and len(new_target_orders) > 1:
        seq = min(max(new_sequence, 1), len(new_target_orders))
        if old_assignment and old_assignment.truck_id == target_truck_id:
            others = [o for o in new_target_orders if o.id != order.id]
            route_candidate = others[:seq - 1] + [order] + others[seq - 1:]
        else:
            route_candidate = new_target_orders[:seq - 1] + [order] + new_target_orders[seq - 1:-1] if len(new_target_orders) > seq else new_target_orders
    else:
        route_candidate = new_target_orders

    optimized = nearest_neighbor_route(route_candidate, DEPOT_LAT, DEPOT_LNG)

    time_check = check_time_window_with_reason(optimized, 480, DEPOT_LAT, DEPOT_LNG)
    if not time_check['ok']:
        return jsonify({
            'error': f"转移失败：调整后的路线存在时间窗冲突\n\n{time_check['reason']}"
        }), 400

    if old_assignment:
        db.session.delete(old_assignment)

    Assignment.query.filter_by(truck_id=target_truck_id).delete()
    for s, o in enumerate(optimized, 1):
        a = Assignment(
            truck_id=target_truck_id,
            order_id=o.id,
            sequence=s,
            total_distance=calculate_total_route_distance(optimized, DEPOT_LAT, DEPOT_LNG),
        )
        db.session.add(a)

    order.status = '已分配'
    db.session.commit()

    trucks = Truck.query.all()
    return jsonify({
        'trucks': [truck_to_dict(t) for t in trucks],
        'order': order_to_dict(order),
    })


@app.route('/api/reoptimize/<int:truck_id>', methods=['POST'])
def reoptimize_truck(truck_id):
    truck = Truck.query.get_or_404(truck_id)
    assignments = Assignment.query.filter_by(truck_id=truck_id).order_by(Assignment.sequence).all()
    orders = [a.order for a in assignments]

    if not orders:
        return jsonify(truck_to_dict(truck))

    optimized = nearest_neighbor_route(orders, DEPOT_LAT, DEPOT_LNG)

    Assignment.query.filter_by(truck_id=truck_id).delete()
    for s, o in enumerate(optimized, 1):
        a = Assignment(
            truck_id=truck_id,
            order_id=o.id,
            sequence=s,
            total_distance=calculate_total_route_distance(optimized, DEPOT_LAT, DEPOT_LNG),
        )
        db.session.add(a)

    db.session.commit()
    return jsonify(truck_to_dict(truck))


@app.route('/api/daily-report', methods=['GET'])
def daily_report():
    report_date_str = request.args.get('date', date.today().isoformat())
    try:
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'error': '无效的日期格式'}), 400

    orders = Order.query.filter_by(order_date=report_date).all()
    trucks = Truck.query.all()

    total_weight = sum(o.weight for o in orders if o.status != '未分配')
    total_orders_assigned = sum(1 for o in orders if o.status != '未分配')
    total_orders_completed = sum(1 for o in orders if o.status == '已完成')

    trucks_report = []
    total_distance = 0
    total_fuel = 0

    for truck in trucks:
        assignments = Assignment.query.filter_by(truck_id=truck.id).all()
        truck_orders = [a.order for a in assignments if a.order.order_date == report_date]
        dist = calculate_total_route_distance(truck_orders, DEPOT_LAT, DEPOT_LNG)
        fuel = dist / 100 * truck.fuel_consumption
        load_weight = sum(o.weight for o in truck_orders)

        total_distance += dist
        total_fuel += fuel

        trucks_report.append({
            'truck_id': truck.id,
            'truck_name': truck.name,
            'plate_number': truck.plate_number,
            'orders_count': len(truck_orders),
            'total_weight': round(load_weight, 2),
            'total_distance': round(dist, 2),
            'fuel_estimated': round(fuel, 2),
            'weight_utilization': round((load_weight / truck.max_weight * 100), 1) if truck.max_weight > 0 else 0,
        })

    return jsonify({
        'date': report_date_str,
        'total_orders': len(orders),
        'total_orders_assigned': total_orders_assigned,
        'total_orders_completed': total_orders_completed,
        'total_weight_tonnes': round(total_weight / 1000, 2),
        'total_distance_km': round(total_distance, 2),
        'total_fuel_liters': round(total_fuel, 2),
        'fuel_cost_estimated': round(total_fuel * 7.5, 2),
        'trucks': trucks_report,
    })


@app.route('/api/orders/import', methods=['POST'])
def import_orders():
    if 'file' not in request.files:
        return jsonify({'error': '未找到文件，请先选择要导入的Excel文件'}), 400

    file = request.files['file']
    if not file.filename:
        return jsonify({'error': '未选择文件'}), 400

    filename = file.filename.lower()
    ext = os.path.splitext(filename)[1]

    if ext not in ('.xls', '.xlsx'):
        return jsonify({'error': f'不支持的文件格式 [{ext}]，请选择 .xls 或 .xlsx 格式的Excel文件'}), 400

    headers = None
    rows_data = []

    try:
        if ext == '.xlsx':
            try:
                wb = load_workbook(file, data_only=True)
                ws = wb.active
                for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    if r_idx == 1:
                        headers = [str(c).strip() if c is not None else '' for c in row]
                    else:
                        if all(c is None or str(c).strip() == '' for c in row):
                            continue
                        rows_data.append(list(row))
            except ImportError:
                return jsonify({'error': '缺少 openpyxl 库，请安装后重试（pip install openpyxl）'}), 500
            except Exception as e:
                return jsonify({'error': f'.xlsx 文件读取失败: {str(e)}\n请确认文件未损坏且为有效Excel格式'}), 400

        elif ext == '.xls':
            try:
                import xlrd
            except ImportError:
                return jsonify({'error': '缺少 xlrd 库，请安装 xlrd==1.2.0 后重试（pip install xlrd==1.2.0）'}), 500

            try:
                file.seek(0)
                wb = xlrd.open_workbook(file_contents=file.read())
                ws = wb.sheet_by_index(0)
                for r_idx in range(ws.nrows):
                    row = ws.row_values(r_idx)
                    if r_idx == 0:
                        headers = [str(c).strip() if c is not None else '' for c in row]
                    else:
                        if all(c is None or (isinstance(c, str) and c.strip() == '') or (not isinstance(c, str) and c == 0) for c in row):
                            continue
                        processed_row = []
                        for c in row:
                            if isinstance(c, float) and c.is_integer():
                                processed_row.append(int(c))
                            else:
                                processed_row.append(c)
                        rows_data.append(processed_row)
            except Exception as e:
                return jsonify({'error': f'.xls 文件读取失败: {str(e)}\n请确认文件未损坏，或另存为 .xlsx 格式后重试'}), 400

    except Exception as e:
        return jsonify({'error': f'文件解析失败: {str(e)}'}), 400

    if not headers:
        return jsonify({'error': '文件为空，找不到表头行'}), 400

    required = ['订单号', '提货地址', '提货纬度', '提货经度',
                '送货地址', '送货纬度', '送货经度', '重量(kg)', '体积(m³)', '提货开始', '提货结束']

    missing_cols = [r for r in required if r not in headers]
    if missing_cols:
        return jsonify({
            'error': f'缺少必填列: {", ".join(missing_cols)}\n\n'
                     f'当前文件表头为: {", ".join([h for h in headers if h])}\n'
                     f'请确保Excel文件包含以下列: {", ".join(required)}'
        }), 400

    header_map = {h: i for i, h in enumerate(headers)}
    imported = 0
    skipped = 0
    errors = []

    for row_idx, row in enumerate(rows_data, start=2):
        try:
            def get_val(key, required=True):
                idx = header_map[key]
                if idx >= len(row):
                    val = None
                else:
                    val = row[idx]
                if val is None or (isinstance(val, str) and val.strip() == ''):
                    if required:
                        raise ValueError(f'列 [{key}] 为空')
                    return None
                return val

            order_no_val = get_val('订单号', required=False)
            order_no = str(order_no_val).strip() if order_no_val else generate_order_no()

            if Order.query.filter_by(order_no=order_no).first():
                errors.append(f'行 {row_idx}: 订单号 [{order_no}] 已存在，跳过')
                skipped += 1
                continue

            def parse_time(val):
                if isinstance(val, (int, float)):
                    total_min = int(round(val * 24 * 60))
                    h = total_min // 60
                    m = total_min % 60
                    return f'{min(h, 23):02d}:{m:02d}'
                s = str(val).strip()
                if ':' in s:
                    parts = s.split(':')
                    return f'{int(parts[0]):02d}:{int(parts[1]):02d}'
                return s

            order = Order(
                order_no=order_no,
                pickup_location=str(get_val('提货地址')).strip(),
                pickup_lat=float(get_val('提货纬度')),
                pickup_lng=float(get_val('提货经度')),
                delivery_location=str(get_val('送货地址')).strip(),
                delivery_lat=float(get_val('送货纬度')),
                delivery_lng=float(get_val('送货经度')),
                weight=float(get_val('重量(kg)')),
                volume=float(get_val('体积(m³)')),
                pickup_window_start=parse_time(get_val('提货开始')),
                pickup_window_end=parse_time(get_val('提货结束')),
                status='未分配',
            )
            db.session.add(order)
            imported += 1
        except ValueError as e:
            errors.append(f'行 {row_idx}: 字段格式错误 - {str(e)}')
        except Exception as e:
            errors.append(f'行 {row_idx}: {str(e)}')

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'数据库写入失败: {str(e)}'}), 500

    message_parts = [f'成功导入 {imported} 条订单']
    if skipped:
        message_parts.append(f'{skipped} 条因重复订单号跳过')
    if errors:
        message_parts.append(f'{len(errors)} 条失败')

    all_orders = Order.query.order_by(Order.created_at.desc()).all()

    return jsonify({
        'imported': imported,
        'skipped': skipped,
        'errors': errors,
        'message': '，'.join(message_parts),
        'orders': [order_to_dict(o) for o in all_orders],
    })


@app.route('/api/schedule/export', methods=['GET'])
def export_schedule():
    wb = Workbook()

    ws1 = wb.active
    ws1.title = '调度总览'

    headers1 = ['卡车名称', '车牌号', '订单数', '装载重量(kg)', '载重利用率(%)',
                '装载体积(m³)', '容积利用率(%)', '行驶里程(km)', '预估油耗(L)']
    ws1.append(headers1)

    trucks = Truck.query.all()
    for truck in trucks:
        info = truck_to_dict(truck)
        ws1.append([
            info['name'], info['plate_number'], info['orders_count'],
            info['current_weight'], info['weight_utilization'],
            info['current_volume'], info['volume_utilization'],
            info['total_distance'], info['fuel_estimated'],
        ])

    ws2 = wb.create_sheet('车辆路线详情')
    headers2 = ['卡车名称', '车牌号', '顺序', '订单号', '类型', '地点', '时间窗口', '重量(kg)', '体积(m³)']
    ws2.append(headers2)

    for truck in trucks:
        info = truck_to_dict(truck)
        for o in info['orders']:
            ws2.append([
                info['name'], info['plate_number'], o.get('sequence', ''),
                o['order_no'], '提货', o['pickup_location'],
                f"{o['pickup_window_start']}-{o['pickup_window_end']}", o['weight'], o['volume'],
            ])
            ws2.append([
                info['name'], info['plate_number'], o.get('sequence', ''),
                o['order_no'], '送货', o['delivery_location'], '-', o['weight'], o['volume'],
            ])

    ws3 = wb.create_sheet('未分配订单')
    headers3 = ['订单号', '提货地址', '送货地址', '重量(kg)', '体积(m³)', '时间窗口', '状态']
    ws3.append(headers3)

    unassigned = Order.query.filter_by(status='未分配').all()
    for o in unassigned:
        ws3.append([
            o.order_no, o.pickup_location, o.delivery_location,
            o.weight, o.volume,
            f"{o.pickup_window_start}-{o.pickup_window_end}", o.status,
        ])

    filename = f"调度方案_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename,
    )


@app.route('/api/sample-orders', methods=['POST'])
def create_sample_orders():
    samples = [
        {
            'pickup_location': '上海港国际集装箱码头',
            'pickup_lat': 31.3356, 'pickup_lng': 121.6120,
            'delivery_location': '苏州工业园区',
            'delivery_lat': 31.3180, 'delivery_lng': 120.6200,
            'weight': 3500, 'volume': 15,
            'pickup_window_start': '08:00', 'pickup_window_end': '10:00',
        },
        {
            'pickup_location': '外高桥保税区',
            'pickup_lat': 31.3400, 'pickup_lng': 121.5790,
            'delivery_location': '无锡新区物流园',
            'delivery_lat': 31.4912, 'delivery_lng': 120.3120,
            'weight': 5000, 'volume': 20,
            'pickup_window_start': '09:00', 'pickup_window_end': '11:00',
        },
        {
            'pickup_location': '洋山深水港',
            'pickup_lat': 30.6100, 'pickup_lng': 121.9900,
            'delivery_location': '杭州余杭区',
            'delivery_lat': 30.3910, 'delivery_lng': 120.0010,
            'weight': 4200, 'volume': 18,
            'pickup_window_start': '10:00', 'pickup_window_end': '12:00',
        },
        {
            'pickup_location': '浦东机场货运站',
            'pickup_lat': 31.1443, 'pickup_lng': 121.8083,
            'delivery_location': '上海松江工业区',
            'delivery_lat': 31.0320, 'delivery_lng': 121.2230,
            'weight': 1500, 'volume': 8,
            'pickup_window_start': '08:30', 'pickup_window_end': '10:30',
        },
        {
            'pickup_location': '闵行开发区',
            'pickup_lat': 30.9760, 'pickup_lng': 121.3880,
            'delivery_location': '南通港闸区',
            'delivery_lat': 32.0160, 'delivery_lng': 120.8640,
            'weight': 3800, 'volume': 16,
            'pickup_window_start': '09:30', 'pickup_window_end': '11:30',
        },
        {
            'pickup_location': '宝山钢铁物流园',
            'pickup_lat': 31.3990, 'pickup_lng': 121.4890,
            'delivery_location': '常州新北区',
            'delivery_lat': 31.8240, 'delivery_lng': 119.9590,
            'weight': 6000, 'volume': 25,
            'pickup_window_start': '08:00', 'pickup_window_end': '09:30',
        },
        {
            'pickup_location': '青浦物流中心',
            'pickup_lat': 31.1550, 'pickup_lng': 121.1140,
            'delivery_location': '嘉兴南湖区',
            'delivery_lat': 30.7460, 'delivery_lng': 120.7560,
            'weight': 2800, 'volume': 12,
            'pickup_window_start': '10:30', 'pickup_window_end': '12:30',
        },
        {
            'pickup_location': '嘉定汽车城',
            'pickup_lat': 31.3840, 'pickup_lng': 121.2460,
            'delivery_location': '南京江宁开发区',
            'delivery_lat': 31.9480, 'delivery_lng': 118.8330,
            'weight': 4500, 'volume': 22,
            'pickup_window_start': '09:00', 'pickup_window_end': '11:00',
        },
    ]

    today = date.today()
    created = []
    for s in samples:
        order = Order(
            order_no=generate_order_no(),
            pickup_location=s['pickup_location'],
            pickup_lat=s['pickup_lat'],
            pickup_lng=s['pickup_lng'],
            delivery_location=s['delivery_location'],
            delivery_lat=s['delivery_lat'],
            delivery_lng=s['delivery_lng'],
            weight=s['weight'],
            volume=s['volume'],
            pickup_window_start=s['pickup_window_start'],
            pickup_window_end=s['pickup_window_end'],
            status='未分配',
            order_date=today,
        )
        db.session.add(order)
        created.append(order)

    db.session.commit()
    return jsonify({
        'message': f'已创建 {len(created)} 条示例订单',
        'orders': [order_to_dict(o) for o in created],
    })


@app.route('/api/clear-orders', methods=['POST'])
def clear_orders():
    Assignment.query.delete()
    Order.query.delete()
    db.session.commit()
    return jsonify({'message': '已清空所有订单和分配'})


if __name__ == '__main__':
    os.makedirs('templates', exist_ok=True)
    os.makedirs('static', exist_ok=True)
    app.run(debug=True, host='0.0.0.0', port=5000)
