"""Pure time-phased MPS and MRP. No I/O, model calls or database access."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING

from data.manufacturing_synthetic.bom import component_factors

ZERO = Decimal(0)


def rounded(qty, uom):
    step = Decimal(1) if uom == "Nos" else Decimal(".001")
    return (qty / step).to_integral_value(rounding=ROUND_CEILING) * step


def calculate(request, items, boms, bom_lines, demands, supplies, firm_requirements=()):
    catalog = {i.sku: i for i in items}
    if len(catalog) != len(items):
        raise ValueError("Duplicate SKU or unsupported multiple warehouses per SKU")
    selected = sorted(request.finished_products or [i.sku for i in items if i.kind == "finished"])
    if any(sku not in catalog or catalog[sku].kind != "finished" for sku in selected):
        raise ValueError("Unknown finished product")
    for bom in boms:
        if bom["sku"] not in catalog or bom.get("stock_uom", catalog[bom["sku"]].uom) != catalog[bom["sku"]].uom:
            raise ValueError("BOM output UOM mismatch")
    factors = component_factors(boms, bom_lines)
    recipes = defaultdict(list)
    for row in factors:
        fg, raw = catalog.get(row["finished"]), catalog.get(row["component"])
        if not fg or not raw or raw.kind != "raw" or raw.uom != row["uom"]:
            raise ValueError("BOM identity or UOM mismatch")
        recipes[fg.sku].append(row)
    for sku in selected:
        if not recipes[sku]:
            raise ValueError("Missing BOM")
    weeks = [request.start_date + timedelta(weeks=n) for n in range(request.horizon_weeks)]
    finish = weeks[-1] + timedelta(days=7)
    warnings, mps, materials, pegging, recommendations = [], [], [], [], []
    firm = defaultdict(lambda: ZERO)
    seen = set()
    for s in supplies:
        if s.id in seen or s.sku not in catalog:
            raise ValueError("Duplicate supply ID or unknown SKU")
        seen.add(s.id)
        qty = s.ordered - s.received - s.cancelled
        if qty and s.due < request.start_date:
            warnings.append(f"Overdue supply excluded pending a revised ETA: {s.id}")
        elif s.due < finish and qty:
            # Conservative weekly timing: stock is available on the next Monday.
            week = s.due + timedelta(days=(-s.due.weekday()) % 7)
            firm[s.sku, week] += qty
    demand = {}
    for d in demands:
        if d.sku not in selected or d.week not in weeks or (d.sku, d.week) in demand:
            raise ValueError("Duplicate or out-of-scope demand bucket")
        demand[d.sku, d.week] = d
    gross = defaultdict(lambda: ZERO)
    for row in firm_requirements:
        if row["sku"] not in catalog or row["uom"] != catalog[row["sku"]].uom:
            raise ValueError("Firm production material UOM mismatch")
        qty = Decimal(str(row["qty"]))
        if not qty.is_finite() or qty < 0:
            raise ValueError("Invalid firm production requirements")
        if row["week"] in weeks:
            gross[row["sku"], row["week"]] += qty
            pegging.append(dict(row, source="Existing Work Order"))

    for sku in selected:
        item = catalog[sku]
        available = item.on_hand - item.allocated
        for week in weeks:
            d = demand.get((sku, week))
            forecast = d.forecast if d and request.demand_policy == "consume_forecast" else ZERO
            booked = d.confirmed if d else ZERO
            outstanding = booked - d.delivered - d.cancelled if d else ZERO
            consumed = min(forecast, booked - d.cancelled if d else ZERO)
            effective = outstanding + forecast - consumed + (d.backlog if d else ZERO)
            receipt = firm[sku, week]
            planned = rounded(max(ZERO, effective + item.safety_stock - available - receipt), item.uom)
            closing = available + receipt + planned - effective
            release = week - timedelta(days=request.production_lead_days)
            if planned and release < request.start_date:
                warnings.append(f"Production release is before cutoff: {sku} {release}")
            mps.append(dict(week=week, sku=sku, uom=item.uom, forecast=forecast,
                            confirmed_orders=booked, delivered=d.delivered if d else ZERO,
                            cancelled=d.cancelled if d else ZERO, outstanding_orders=outstanding,
                            past_due_orders=d.backlog if d else ZERO, consumed_forecast=consumed,
                            effective_demand=effective, opening_available=available,
                            scheduled_production=receipt, safety_stock=item.safety_stock,
                            planned_production=planned, production_release_date=release,
                            projected_balance=closing))
            for row in recipes[sku]:
                qty = rounded(planned * row["factor"], row["uom"])
                if not qty:
                    continue
                required_week = release - timedelta(days=release.weekday())
                if required_week < request.start_date:
                    required_week = request.start_date
                gross[row["component"], required_week] += qty
                pegging.append(dict(sku=row["component"], finished=sku, week=required_week,
                                    required_date=release, production_qty=planned,
                                    factor=row["factor"], qty=qty, uom=row["uom"],
                                    bom_id=row["bom_id"], source="Planned production"))
            available = closing

    relevant = sorted({r["component"] for sku in selected for r in recipes[sku]} |
                      {r["sku"] for r in firm_requirements})
    for sku in relevant:
        item = catalog[sku]
        available = item.on_hand - item.allocated
        firm_balance = available
        for week in weeks:
            requirement = gross[sku, week]
            receipt = firm[sku, week]
            net_before_plan = available + receipt - requirement
            net = max(ZERO, item.safety_stock - net_before_plan)
            planned = rounded(net, item.uom)
            closing = net_before_plan + planned
            firm_balance += receipt - requirement
            release = week - timedelta(days=item.lead_days)
            late = planned > 0 and release < request.start_date
            row = dict(sku=sku, week=week, warehouse=item.warehouse, uom=item.uom,
                       opening_available=available, gross_requirements=requirement,
                       scheduled_receipts=receipt, net_available=net_before_plan,
                       net_requirements=net, shortage=max(ZERO, -net_before_plan),
                       safety_stock=item.safety_stock, planned_order_receipts=planned,
                       projected_balance=closing, firm_only_balance=firm_balance,
                       planned_order_release_date=release if planned else None,
                       lead_time_shortage=late)
            materials.append(row)
            if planned:
                recommendations.append(dict(row, supplier=item.supplier, lead_days=item.lead_days,
                                            lead_samples=item.lead_samples, lead_basis=item.lead_basis,
                                            earliest_feasible_receipt=request.start_date + timedelta(days=item.lead_days)))
            available = closing
    totals = defaultdict(lambda: ZERO)
    for r in recommendations:
        totals[r["uom"]] += r["planned_order_receipts"]
    return dict(demand_and_production=mps, materials=materials, pegging=pegging,
                recommendations=recommendations, warnings=sorted(set(warnings)),
                summary=dict(planned_production=sum((r["planned_production"] for r in mps), ZERO),
                             shortage_buckets=sum(r["net_requirements"] > 0 for r in materials),
                             purchase_by_uom=dict(sorted(totals.items())),
                             earliest_shortage=min((r["week"] for r in materials if r["net_requirements"] > 0), default=None)))
