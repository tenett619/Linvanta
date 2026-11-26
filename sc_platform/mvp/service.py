from datetime import date, timedelta
from math import ceil

from .database import DEMO_DATE


def calendar_day(offset):
    return (date.fromisoformat(DEMO_DATE) + timedelta(days=offset)).isoformat()


def historical_demand(snapshot):
    return [row for row in snapshot["demand_history"] if row.day < 0]


def overview(snapshot):
    products = {row.sku: row for row in snapshot["products"]}
    names = {row.id: row.name for row in snapshot["suppliers"]}
    orders = snapshot["purchase_orders"]
    shipments = {row.order_id: row for row in snapshot["shipments"]}
    eta_exceptions = {}
    for order in orders:
        if order.received_day is not None or order.id not in shipments:
            continue
        eta = shipments[order.id].expected_day
        reasons = []
        if eta > order.due_day:
            reasons.append("晚于承诺交期")
        if eta < 0:
            reasons.append("预计到达日已过")
        if reasons:
            eta_exceptions[order.id] = reasons
    inventory = [
        dict(sku=row.sku, product=products[row.sku].name, category=products[row.sku].category,
             warehouse=row.warehouse, available=row.available, safety_stock=row.safety_stock,
             reorder_level=row.reorder_level,
             warning="低于安全库存" if row.available < row.safety_stock else
             "达到补货点" if row.available <= row.reorder_level else "正常")
        for row in snapshot["inventory"]
    ]
    suppliers = []
    for row in snapshot["suppliers"]:
        supplied = [order for order in orders if order.supplier_id == row.id]
        received = [order for order in supplied if order.received_day is not None]
        late_open = sum(order.received_day is None and order.due_day < 0 for order in supplied)
        # Per SKU prefer the last actual receipt; if none exists, use the next
        # outstanding PO's booked price. Receipt chronology is independent of PO IDs.
        price_orders = sorted(supplied, key=lambda order: (
            order.received_day is not None,
            order.received_day if order.received_day is not None else -abs(order.due_day),
            order.id,
        ))
        suppliers.append(dict(
            id=row.id, name=row.name, location=row.location, lead_days=row.lead_days,
            prices={order.sku: order.unit_cost_cents / 100 for order in price_orders},
            received_count=len(received),
            on_time_count=sum(order.received_day <= order.due_day for order in received),
            overdue_open=late_open,
        ))
    purchases = [
        dict(id=row.id, supplier=names[row.supplier_id], sku=row.sku, quantity=row.quantity,
             unit_price=row.unit_cost_cents / 100, due=calendar_day(row.due_day),
             eta=calendar_day(shipments[row.id].expected_day)
             if row.received_day is None and row.id in shipments else None,
             eta_exceptions=eta_exceptions.get(row.id, []),
             status="已收货" if row.received_day is not None else
             "逾期" if row.due_day < 0 else "待收货")
        for row in orders
    ]
    in_transit = [row for row in orders if row.received_day is None and row.id in shipments]
    risks = [f'{row["warehouse"]} · {row["sku"]} · {row["warning"]}'
             for row in inventory if row["warning"] != "正常"]
    for row in purchases:
        reasons = (["采购单已逾期"] if row["status"] == "逾期" else []) + row["eta_exceptions"]
        if reasons:
            risks.append(f'采购单 #{row["id"]} · ' + ' · '.join(reasons))
    demand_history = [
        dict(sku=row.sku, date=calendar_day(row.day), units=row.units)
        for row in historical_demand(snapshot)
    ]
    return dict(
        demand_history=demand_history,
        date=DEMO_DATE, suppliers=suppliers, inventory=inventory, purchases=purchases, risks=risks,
        metrics=dict(suppliers=len(suppliers), open_orders=sum(row.received_day is None for row in orders),
                     inventory_units=sum(row["available"] for row in inventory), in_transit=len(in_transit),
                     delayed_shipments=len(eta_exceptions),
                     risks=len(risks)),
    )


def simulate(snapshot, sku, event, magnitude, target_id=None, horizon=14):
    inventory = sum(row.available for row in snapshot["inventory"] if row.sku == sku)
    history = [row.units for row in historical_demand(snapshot) if row.sku == sku and row.day >= -30]
    if not history:
        raise ValueError("该 SKU 没有需求历史")
    demand = sum(history) / len(history)
    orders = [row for row in snapshot["purchase_orders"] if row.sku == sku and row.received_day is None]
    shipments = {row.order_id: row for row in snapshot["shipments"]}
    affected = {
        row.id for row in orders if
        (event == "supplier_delay" and row.supplier_id == target_id)
        or (event == "shipment_delay" and row.id == target_id and row.id in shipments)
    }
    if event != "demand_increase" and not affected:
        raise ValueError("该事件没有匹配的未完成订单")

    def project(disrupted):
        arrivals = {}
        daily = demand * (1 + magnitude / 100) if disrupted and event == "demand_increase" else demand
        for row in orders:
            eta = shipments[row.id].expected_day if row.id in shipments else row.due_day
            if disrupted and row.id in affected:
                eta += magnitude
            eta = max(1, eta)
            arrivals[eta] = arrivals.get(eta, 0) + row.quantity
        available = inventory
        unmet = 0
        first_shortage = None
        for day in range(1, horizon + 1):
            available += arrivals.get(day, 0)
            required = ceil(day * daily) - ceil((day - 1) * daily)
            if available < required:
                unmet += required - available
                first_shortage = first_shortage or calendar_day(day)
            available = max(available - required, 0)
        return dict(available=available, unfulfilled=unmet, first_shortage=first_shortage,
                    fulfillment_pct=round(100 * (1 - unmet / ceil(horizon * daily)), 1) if daily else 100)

    baseline, disrupted = project(False), project(True)
    extra_units = max(0, disrupted["unfulfilled"] - baseline["unfulfilled"])
    costs = [row.unit_cost_cents for row in snapshot["purchase_orders"] if row.sku == sku]
    cost = round(extra_units * min(costs) * 0.25 / 100, 2) if costs else None
    return dict(baseline=baseline, disrupted=disrupted, extra_cost=cost, horizon=horizon,
                options=["加急采购可降低缺货风险，但需要确认产能和额外费用。",
                         "跨仓调拨可利用现有库存，但需核对调拨时效及调出仓的安全库存。"],
                assumptions="合并各仓库存，以近 30 日平均需求推演；缺货需求按当日未履约处理。"
                            "费用按新增未履约量 × 最低历史采购单价 × 25% 估算加急溢价（USD）。")
