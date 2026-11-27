"""Version 3 fixtures for the standalone synthetic operations snapshot."""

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


def v2_demand_history():
    """Exact previous demand fixture, used to detect edits before refresh."""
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



# Monday through Sunday. Schedules represent separate synthetic production cells.
# Motors run mostly weekdays; boards have a Saturday test shift; bearings and
# connectors feed lines with weekend coverage; couplings have a Mon–Thu schedule.
OPERATING_PROFILES = {
    "MTR-01": ((1.22, 1.06, .99, 1.17, .82, .20, .07), .27),
    "PCB-02": ((.81, 1.07, 1.23, 1.04, .92, 1.12, .24), .32),
    "BRG-03": ((.97, 1.05, .96, 1.05, 1.01, .99, .93), .18),
    "SNS-04": ((.76, 1.24, .86, 1.23, 1.04, .66, 1.06), .34),
    "CON-05": ((1.02, .92, 1.07, .92, 1.01, 1.04, 1.02), .23),
    "CPL-06": ((1.11, 1.25, 1.19, 1.03, .31, .07, .03), .30),
    "PNE-07": ((.89, .79, 1.20, 1.07, 1.12, .89, .47), .33),
}


def demand_history():
    """Synthetic component demand, with independent operating changes by SKU."""
    first_weekday = date.fromisoformat(DEMO_DATE).weekday() - HISTORY_DAYS
    plant_rng = Random(DEMAND_SEED + 3_000)
    plant_effects = [plant_rng.uniform(.96, 1.04) for _ in range(HISTORY_DAYS)]

    for index, (sku, _, _, base, noise, trend, spike) in enumerate(PRODUCTS):
        rng = Random(DEMAND_SEED + 3_001 + index)
        schedule, swing = OPERATING_PROFILES[sku]
        weeks = [rng.uniform(1 - swing, 1 + swing) for _ in range(HISTORY_DAYS // 7)]
        slowdown_start = rng.randrange(14, 74)
        slowdown_end = slowdown_start + rng.randint(5, 12)
        growth_start = rng.randrange(slowdown_end, HISTORY_DAYS - 12)
        reduced_capacity, new_capacity = rng.uniform(.58, .82), rng.uniform(1.08, 1.35)
        operating_days = [i for i in range(4, HISTORY_DAYS)
                          if schedule[(first_weekday + i) % 7] >= .60]
        batches = {i: rng.uniform(.9, 1.7) * spike * base
                   for i in rng.sample(operating_days, rng.randint(3, 5))}
        for i, plant in enumerate(plant_effects):
            weekday = (first_weekday + i) % 7
            capacity = reduced_capacity if slowdown_start <= i < slowdown_end else 1
            if i >= growth_start:
                capacity *= new_capacity
            level = base * (1 + trend * (i / (HISTORY_DAYS - 1) - .5))
            regular = level * schedule[weekday] * weeks[i // 7] * capacity * plant
            normal_variation = 1 + rng.triangular(-noise, noise)
            yield sku, i - HISTORY_DAYS, max(0, round(regular * normal_variation + batches.get(i, 0)))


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
