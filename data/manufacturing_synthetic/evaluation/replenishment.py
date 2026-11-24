"""Paired raw-material replenishment trials using only as-of decision inputs."""

from collections import Counter, defaultdict
from datetime import timedelta
from math import ceil, sqrt
from random import Random
from statistics import mean, stdev

from forecast_protocol import stockout_rate
from forecasting import records
from bom import component_factors

BASELINE = "Trailing-mean baseline"
FORECAST = "BOM-exploded demand forecast"
SERVICE_Z = 1.28
LOOKBACK = 8
REPLICATES = 20
SIM_SEED = 704102


def completed_supplier_orders(directory):
    """One full-receipt observation per PO, even when it has several lines."""
    orders = {}
    for row in records(directory, "supplier_lead_times"):
        key = row["purchase_order_id"]
        event = (row["supplier_id"], row["final_receipt"], row["final_days"])
        if orders.setdefault(key, event) != event:
            raise ValueError(f"Inconsistent supplier receipt observations for {key}")
    return sorted((supplier, day, int(days)) for supplier, day, days in orders.values() if day)


def visible_leads(events, supplier, origin):
    visible = [delay for key, complete, delay in events if key == supplier and complete < origin]
    if not visible:
        raise ValueError(f"No completed lead times known for {supplier} before {origin}")
    return visible


def initial_state(directory, raw_skus, origin, scales):
    """Turn opening balances and prior movements into a replay starting position."""
    on_hand, in_transit = Counter(), Counter()
    arrivals = defaultdict(Counter)
    for row in records(directory, "inventory_movements"):
        if row["sku"] in raw_skus and row["posting_date"] < origin:
            on_hand[row["sku"]] += round(float(row["qty_delta"]) * scales[row["sku"]])
    orders = {row["id"]: row for row in records(directory, "purchase_orders") if row["order_date"] < origin}
    lines = {row["id"]: row for row in records(directory, "purchase_lines") if row["order_id"] in orders}
    for row in lines.values():
        in_transit[row["sku"]] += round(float(row["qty"]) * scales[row["sku"]])
    receipts = {row["id"]: row["posting_date"] for row in records(directory, "purchase_receipts")}
    for row in records(directory, "receipt_lines"):
        if row["purchase_line_id"] not in lines:
            continue
        sku, when = row["sku"], receipts[row["receipt_id"]]
        qty = round(float(row["qty"]) * scales[sku])
        if when < origin:
            in_transit[sku] -= qty
        else:
            # Historical arrivals enter the environment only after their
            # posting week; policy receives outstanding quantity, not the date.
            from datetime import date
            lag = (date.fromisoformat(when) - date.fromisoformat(origin)).days
            arrivals[ceil(lag / 7)][sku] += qty
    if any(qty < 0 for qty in on_hand.values()) or any(qty < 0 for qty in in_transit.values()):
        raise ValueError("Invalid starting stock or pending orders")
    return on_hand, in_transit, arrivals


def safety_deviation(history):
    errors = [history[t] - mean(history[t-LOOKBACK:t]) for t in range(max(LOOKBACK, len(history) - 26), len(history))]
    return stdev(errors) if len(errors) > 1 else 0


def inventory_decision(history, profile, planning_lead, position):
    """Make an as-of purchase decision in integer stock increments."""
    safety = SERVICE_Z * safety_deviation(history) * sqrt(planning_lead + 1)
    if not profile:
        raise ValueError("Decision requires a nonempty forecast")
    projected = list(profile) + [profile[-1]] * max(0, planning_lead + 1 - len(profile))
    reorder_point = ceil(sum(projected[:planning_lead]) + safety)
    order_up_to = ceil(sum(projected[:planning_lead + 1]) + safety)
    ordered = max(0, order_up_to - position) if position <= reorder_point else 0
    return ordered, reorder_point, order_up_to, safety


def components(directory, finished_skus, raw_skus):
    weights = defaultdict(list)
    for row in component_factors(records(directory, "boms"), records(directory, "bom_lines")):
        sku = row["component"]
        output = row["finished"]
        if sku not in raw_skus or output not in finished_skus:
            raise ValueError("Unexpected BOM identity")
        weights[sku].append((finished_skus.index(output), float(row["factor"])))
    return weights


def run_trials(directory, raw, finished, demand_predictions, training_weeks):
    items = {row["id"]: row for row in records(directory, "items")}
    scales = {sku: 1 if unit == "Nos" else 1000 for sku, unit in zip(raw.skus, raw.units, strict=True)}
    weights = components(directory, finished.skus, raw.skus)
    events = completed_supplier_orders(directory)
    origin = raw.start + timedelta(weeks=training_weeks)
    starting_stock, starting_transit, legacy_arrivals = initial_state(directory, set(raw.skus), str(origin), scales)
    days_and_inputs = {}
    for week in range(training_weeks, raw.values.shape[1]):
        stamp = str(raw.start + timedelta(weeks=week))
        for index, sku in enumerate(raw.skus):
            supplier = items[sku]["supplier_id"]
            leads = visible_leads(events, supplier, stamp)
            unit_scale = scales[sku]
            history = tuple(round(qty * unit_scale) for qty in raw.values[index, :week])
            baseline = [mean(history[-LOOKBACK:])] * 4
            forecast = [
                sum(float(demand_predictions[week][index, h]) * weight * unit_scale
                    for index, weight in weights[sku])
                for h in range(4)
            ]
            days_and_inputs[week, sku] = (stamp, supplier, leads, history, baseline, forecast)

    output = []
    suppliers = sorted({items[sku]["supplier_id"] for sku in raw.skus})
    for replicate in range(REPLICATES):
        rng = Random(SIM_SEED + replicate)
        delays = {
            (week, supplier): rng.random()
            for week in range(training_weeks, raw.values.shape[1]) for supplier in suppliers
        }
        for policy in (BASELINE, FORECAST):
            arrivals = defaultdict(Counter, {week: lots.copy() for week, lots in legacy_arrivals.items()})
            stock, transit, backlog = starting_stock.copy(), starting_transit.copy(), Counter()
            for week in range(training_weeks, raw.values.shape[1]):
                offset = week - training_weeks
                for index, sku in enumerate(raw.skus):
                    stamp, supplier, leads, history, baseline, forecast = days_and_inputs[week, sku]
                    scale = scales[sku]
                    received = arrivals[offset][sku]
                    stock[sku] += received
                    transit[sku] -= received
                    old_served = min(backlog[sku], stock[sku])
                    stock[sku] -= old_served
                    backlog[sku] -= old_served
                    before, outstanding_before, backlog_before = stock[sku], transit[sku], backlog[sku]
                    profile = baseline if policy == BASELINE else forecast
                    lead = max(1, ceil(mean(leads) / 7))
                    ordered, reorder, target, safety = inventory_decision(
                        history, profile, lead, before + outstanding_before - backlog_before,
                    )
                    if ordered:
                        drawn_days = leads[int(delays[week, supplier] * len(leads))]
                        arrivals[offset + max(1, ceil(drawn_days / 7))][sku] += ordered
                    # Only the simulated environment observes the draw above.
                    transit[sku] += ordered
                    demand = round(raw.values[index, week] * scale)
                    filled = min(stock[sku], demand)
                    stock[sku] -= filled
                    backlog[sku] += demand - filled
                    if stock[sku] < 0 or transit[sku] < 0 or backlog[sku] < 0:
                        raise ValueError("Inventory replay violated a physical balance")
                    output.append({
                        "classification": "SYNTHETIC", "policy": policy, "replicate": replicate + 1,
                        "week_start": stamp, "sku": sku, "uom": raw.units[index], "supplier_id": supplier,
                        "visible_completed_orders": len(leads), "estimated_lead_weeks": lead,
                        "historical_arrival_qty": legacy_arrivals.get(offset, {}).get(sku, 0) / scale,
                        "received_qty": received / scale, "old_backlog_filled_qty": old_served / scale,
                        "on_hand_before_new_demand": before / scale, "pending_before_order": outstanding_before / scale,
                        "backlog_before_demand": backlog_before / scale, "safety_stock": safety / scale,
                        "reorder_point": reorder / scale, "order_up_to": target / scale,
                        "ordered_qty": ordered / scale, "demand_qty": demand / scale,
                        "filled_new_qty": filled / scale, "unmet_new_qty": (demand - filled) / scale,
                        "ending_stock_qty": stock[sku] / scale, "ending_pending_qty": transit[sku] / scale,
                        "ending_backlog_qty": backlog[sku] / scale,
                        "average_on_hand_qty": (before + stock[sku]) / (2 * scale),
                        "average_on_hand_value_usd": (before + stock[sku]) * float(items[sku]["valuation_rate_usd"]) / (2 * scale),
                    })
    return output


def summarize_trials(rows):
    per_sku, per_run = defaultdict(list), defaultdict(list)
    for row in rows:
        group = row["policy"], row["replicate"]
        per_run[group].append(row)
        per_sku[(*group, row["sku"])].append(row)
    sku_results = []
    for (policy, replicate, sku), observations in sorted(per_sku.items()):
        demand = sum(row["demand_qty"] for row in observations)
        filled = sum(row["filled_new_qty"] for row in observations)
        sku_results.append({
            "classification": "SYNTHETIC", "policy": policy, "replicate": replicate, "sku": sku,
            "uom": observations[0]["uom"], "fill_rate": filled / demand if demand else None,
            "average_on_hand_qty": mean(row["average_on_hand_qty"] for row in observations),
            "ending_backlog_qty": observations[-1]["ending_backlog_qty"],
        })
    fill_by_run = defaultdict(list)
    for row in sku_results:
        if row["fill_rate"] is not None:
            fill_by_run[row["policy"], row["replicate"]].append(row["fill_rate"])
    replication = []
    for (policy, replicate), observations in sorted(per_run.items()):
        dates = {row["week_start"] for row in observations}
        replication.append({
            "classification": "SYNTHETIC", "policy": policy, "replicate": replicate,
            "stockout_rate": float(stockout_rate((row["demand_qty"], row["unmet_new_qty"]) for row in observations)),
            "macro_sku_fill_rate": mean(fill_by_run[policy, replicate]),
            "average_on_hand_value_usd": sum(row["average_on_hand_value_usd"] for row in observations) / len(dates),
            "holding_cost_usd": None, "emergency_cost_usd": None,
        })
    summary = []
    for policy in (BASELINE, FORECAST):
        runs = [row for row in replication if row["policy"] == policy]
        summary.append({
            "classification": "SYNTHETIC", "policy": policy, "replicates": len(runs),
            **{name: mean(row[name] for row in runs)
               for name in ("stockout_rate", "macro_sku_fill_rate", "average_on_hand_value_usd")},
            "holding_cost_usd": None, "emergency_cost_usd": None,
        })
    return summary, replication, sku_results
