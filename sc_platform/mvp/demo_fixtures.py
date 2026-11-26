"""Version 2 fixtures for the standalone synthetic operations snapshot."""

from datetime import date, timedelta
from random import Random

from .models import Demand, Inventory, Product, PurchaseOrder, Shipment, Supplier

DEMO_DATE = "2026-11-01"
HISTORY_DAYS = 112
DEMAND_SEED = 261101

# SKU, name, category, typical daily units, volatility, window trend, catch-up spike.
PRODUCTS = (
    ("MTR-01", "伺服电机", "动力", 10, .13, .12, .32),
    ("PCB-02", "工业控制板", "电子", 19, .12, -.08, .24),
    ("BRG-03", "精密轴承", "机械", 35, .10, .09, .16),
    ("SNS-04", "接近传感器", "电子", 15, .20, .23, .38),
    ("CON-05", "工业连接器", "电子", 43, .14, .05, .27),
    ("CPL-06", "弹性联轴器", "机械", 8, .18, -.13, .38),
    ("PNE-07", "气动阀组", "气动", 12, .23, .15, .45),
)


def demand_history():
    """Daily component consumption with common plant effects and local variation."""
    plant_rng = Random(DEMAND_SEED)
    # Sustained softer order intake and one short recovery period across the plant.
    plant_effects = [plant_rng.uniform(.94, 1.06) for _ in range(HISTORY_DAYS)]
    weekdays = (1.02, 1.10, 1.12, 1.08, .97, .52, .32)
    as_of = date.fromisoformat(DEMO_DATE)
    for index, (sku, _, _, base, noise, trend, spike) in enumerate(PRODUCTS):
        rng = Random(DEMAND_SEED + index + 1)
        surge = set(rng.sample(range(7, HISTORY_DAYS - 1), 4))
        slowdown = rng.randrange(27, 76)
        for i, plant in enumerate(plant_effects):
            day = i - HISTORY_DAYS
            weekday = (as_of + timedelta(days=day)).weekday()
            shift = .76 if 43 <= i < 49 else 1.12 if 87 <= i < 90 else 1
            local = .76 if slowdown <= i < slowdown + 4 else 1
            event = 1 + spike if i in surge else 1
            level = base * (1 + trend * (i / (HISTORY_DAYS - 1) - .5))
            qty = level * weekdays[weekday] * plant * shift * local * event
            yield sku, day, max(0, round(qty * (1 + rng.triangular(-noise, noise))))


def seed(session):
    suppliers = (
        (1, "Rhein Motion", "德国 · 汉堡", 18),
        (2, "Kansai Components", "日本 · 大阪", 10),
        (3, "Penang Circuits", "马来西亚 · 槟城", 12),
        (4, "Suzhou Sensing", "中国 · 苏州", 5),
        (5, "Taipei Connector Works", "中国台湾 · 台北", 8),
    )
    session.add_all(Supplier(id=i, name=n, location=loc, lead_days=days) for i,n,loc,days in suppliers)
    session.add_all(Product(sku=sku, name=name, category=category) for sku,name,category,*_ in PRODUCTS)
    session.flush()

    # Warehouse positions are allocations of the SKU's operating buffer, in pieces.
    positions = (
        ("MTR-01", "上海", 42, 30, 55), ("MTR-01", "苏州", 24, 14, 22),
        ("PCB-02", "上海", 128, 55, 90), ("PCB-02", "深圳", 34, 24, 38),
        ("BRG-03", "苏州", 260, 90, 150), ("BRG-03", "深圳", 95, 35, 68),
        ("SNS-04", "上海", 54, 45, 65), ("SNS-04", "深圳", 50, 22, 38),
        ("CON-05", "深圳", 245, 110, 180), ("CON-05", "苏州", 83, 45, 75),
        ("CPL-06", "苏州", 47, 20, 35), ("CPL-06", "上海", 26, 10, 18),
        ("PNE-07", "上海", 73, 26, 46), ("PNE-07", "深圳", 16, 18, 30),
    )
    session.add_all(
        Inventory(sku=sku, warehouse=wh, available=stock, safety_stock=safety, reorder_level=reorder)
        for sku, wh, stock, safety, reorder in positions
    )
    # Committed arrival and actual receipt are offsets from the fixed snapshot.
    orders = (
        (1001, 1, "MTR-01", 100, 12000, 4, None),
        (1002, 3, "PCB-02", 180, 4520, -1, None),
        (1003, 2, "BRG-03", 260, 1850, 10, None),
        (1004, 1, "MTR-01", 80, 11800, -11, -10),
        (1005, 2, "BRG-03", 220, 1810, -9, -9),
        (1006, 4, "SNS-04", 110, 2740, 3, None),
        (1007, 5, "CON-05", 320, 485, 7, None),
        (1008, 1, "CPL-06", 60, 3680, 12, None),
        (1009, 2, "PNE-07", 100, 5640, 8, None),
        (1010, 3, "PCB-02", 160, 4460, -18, -16),
        (1011, 4, "SNS-04", 130, 2690, -14, -15),
        (1012, 5, "CON-05", 300, 472, -12, -12),
        (1013, 1, "CPL-06", 55, 3590, -22, -21),
        (1014, 2, "PNE-07", 90, 5520, -21, -22),
        (1015, 3, "PCB-02", 150, 4490, -33, -33),
        (1016, 4, "SNS-04", 80, 2810, 13, None),
    )
    session.add_all(
        PurchaseOrder(id=i, supplier_id=supplier, sku=sku, quantity=qty, unit_cost_cents=price,
                      due_day=due, received_day=received)
        for i, supplier, sku, qty, price, due, received in orders
    )
    session.add_all(Demand(sku=sku, day=day, units=qty) for sku,day,qty in demand_history())
    session.flush()
    inbound = (
        (1001, "汉堡", 4), (1002, "槟城", 3), (1003, "大阪", 9),
        (1006, "苏州", 3), (1007, "台北", 7), (1009, "大阪", 8),
    )
    session.add_all(
        Shipment(id=i, order_id=po, origin=origin, expected_day=eta)
        for i, (po, origin, eta) in enumerate(inbound, 1)
    )
