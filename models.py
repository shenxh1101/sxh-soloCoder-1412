from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()


class Truck(db.Model):
    __tablename__ = 'trucks'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    plate_number = db.Column(db.String(20), unique=True, nullable=False)
    max_weight = db.Column(db.Float, nullable=False)
    max_volume = db.Column(db.Float, nullable=False)
    fuel_consumption = db.Column(db.Float, default=25.0)
    locked = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    assignments = db.relationship('Assignment', backref='truck', lazy=True)


class Order(db.Model):
    __tablename__ = 'orders'

    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(50), unique=True, nullable=False)

    pickup_location = db.Column(db.String(200), nullable=False)
    pickup_lat = db.Column(db.Float, nullable=False)
    pickup_lng = db.Column(db.Float, nullable=False)

    delivery_location = db.Column(db.String(200), nullable=False)
    delivery_lat = db.Column(db.Float, nullable=False)
    delivery_lng = db.Column(db.Float, nullable=False)

    weight = db.Column(db.Float, nullable=False)
    volume = db.Column(db.Float, nullable=False)

    pickup_window_start = db.Column(db.String(10), nullable=False)
    pickup_window_end = db.Column(db.String(10), nullable=False)

    status = db.Column(db.String(20), default='未分配')
    locked = db.Column(db.Boolean, default=False)
    unassigned_reason = db.Column(db.String(500), nullable=True)

    order_date = db.Column(db.Date, default=datetime.utcnow().date)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    assignment = db.relationship('Assignment', backref='order', uselist=False, lazy=True)


class Assignment(db.Model):
    __tablename__ = 'assignments'

    id = db.Column(db.Integer, primary_key=True)
    truck_id = db.Column(db.Integer, db.ForeignKey('trucks.id'), nullable=False)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    sequence = db.Column(db.Integer, nullable=False)
    total_distance = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def init_db(app):
    with app.app_context():
        db.create_all()

        if Truck.query.count() == 0:
            default_trucks = [
                Truck(name='卡车A', plate_number='沪A10001', max_weight=10000, max_volume=40, fuel_consumption=25),
                Truck(name='卡车B', plate_number='沪B20002', max_weight=12000, max_volume=50, fuel_consumption=28),
                Truck(name='卡车C', plate_number='沪C30003', max_weight=8000, max_volume=35, fuel_consumption=22),
            ]
            db.session.add_all(default_trucks)
            db.session.commit()
