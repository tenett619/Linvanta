"""Procurement, supplier delivery and fulfillment calculations."""

from collections import Counter

from .rules import TERMINAL, ZERO, group, line_delivery, mean, ratio, status, sum_complete


def purchase_scope(data, filters, as_of):
    orders = [row for row in data["fact_purchase_orders"]
              if filters.vendor(row) and filters.includes(row["transaction_date"]) and row["transaction_date"] <= as_of]
    po_lines = {row["name"]: row for row in data["fact_purchase_order_items"]}
    by_order = group((row for row in po_lines.values() if filters.line(row)), lambda row: row["parent"])
    receipts = {row["name"]: row for row in data["fact_purchase_receipts"]}
    receipt_lines = [dict(row, posting_date=receipts[row["parent"]]["posting_date"])
                     for row in data["fact_purchase_receipt_items"] if row["parent"] in receipts]
    by_po_line = group(receipt_lines, lambda row: row["purchase_order_item"])

    scoped_orders = []
    for order in orders:
        lines = by_order[order["name"]]
        if filters.line_filtered and not lines:
            continue
        deliveries = [line_delivery(line, [row for row in by_po_line[line["name"]]
                                           if row["purchase_order"] == order["name"]
                                           and row["item_code"] == line["item_code"]], as_of) for line in lines]
        value = sum_complete(line["base_net_amount"] for line in lines) if filters.line_filtered else order["base_grand_total"]
        scoped_orders.append(dict(order, value=value, deliveries=deliveries))
    receipt_lines = [row for row in receipt_lines if filters.line(row) and filters.includes(row["posting_date"])
                     and filters.vendor(receipts[row["parent"]])]
    receipt_ids = {row["parent"] for row in receipt_lines}
    selected_receipts = [row for row in receipts.values() if filters.vendor(row) and filters.includes(row["posting_date"])
                         and (not filters.line_filtered or row["name"] in receipt_ids)]
    return scoped_orders, selected_receipts, receipt_lines, po_lines


def outstanding_line(delivery):
    qty, received = delivery["ordered"], delivery["received"]
    if qty is None or qty <= 0 or received is None:
        return None
    return max(ZERO, qty - received)


def completion_fraction(delivery):
    remaining = outstanding_line(delivery)
    return None if remaining is None else 1 - remaining / delivery["ordered"]


def fulfillment(orders, as_of):
    counts = Counter()
    open_value = []
    unknown_due = 0
    for order in orders:
        lines = order["deliveries"]
        fractions = [completion_fraction(row) for row in lines]
        if not fractions or None in fractions:
            counts["unclassified_orders"] += 1
            if status(order) not in TERMINAL:
                open_value.append(None)
            continue
        if all(value == 1 for value in fractions):
            counts["fully_received_orders"] += 1
        elif any(value > ZERO for value in fractions):
            counts["partially_received_orders"] += 1
        if status(order) in TERMINAL or all(value == 1 for value in fractions):
            continue
        counts["outstanding_purchase_orders"] += 1
        open_lines = [(row, portion) for row, portion in zip(lines, fractions, strict=True) if portion < 1]
        open_value.extend(None if row["line"]["base_net_amount"] is None else
                          row["line"]["base_net_amount"] * outstanding_line(row) / row["ordered"] for row, _ in open_lines)
        due = [row["line"]["schedule_date"] or order["schedule_date"] for row, _ in open_lines]
        if any(day is not None and day < as_of for day in due):
            counts["overdue_purchase_orders"] += 1
        elif None in due:
            unknown_due += 1
    result = {name: counts[name] for name in (
        "outstanding_purchase_orders", "overdue_purchase_orders", "partially_received_orders",
        "fully_received_orders", "unclassified_orders",
    )}
    return result | {
        "unknown_due_orders": unknown_due,
        "receipt_completion_rate": ratio(counts["fully_received_orders"], len(orders) - counts["unclassified_orders"]),
    }, sum_complete(open_value)


def price_variance(receipt_lines, po_lines):
    total = ZERO
    eligible = 0
    for row in receipt_lines:
        po = po_lines.get(row["purchase_order_item"])
        if po is None or po["parent"] != row["purchase_order"] or po["item_code"] != row["item_code"]:
            continue
        if (None in (row["base_rate"], po["base_rate"], row["stock_qty"])
                or any(not line["conversion_factor"] or line["conversion_factor"] <= ZERO for line in (po, row))):
            continue
        total += (row["base_rate"] / row["conversion_factor"] - po["base_rate"] / po["conversion_factor"]) * row["stock_qty"]
        eligible += 1
    return {"value": total if eligible else None, "eligible_lines": eligible,
            "excluded_lines": len(receipt_lines) - eligible}


def procurement(orders, receipts, receipt_lines, po_lines, open_value, *, line_filtered):
    spend = sum_complete(order["value"] for order in orders)
    receipt_value = sum_complete(row["base_net_amount"] for row in receipt_lines) if line_filtered else sum_complete(row["base_grand_total"] for row in receipts)
    fractions = [completion_fraction(row) for order in orders for row in order["deliveries"]]
    known = [value for value in fractions if value is not None]
    return {
        "total_purchase_spend": spend, "purchase_order_count": len(orders),
        "average_purchase_order_value": ratio(spend, len(orders)), "outstanding_purchase_order_value": open_value,
        "purchase_price_variance": price_variance(receipt_lines, po_lines),
        "purchase_order_fulfillment_rate": mean(known), "eligible_fulfillment_lines": len(known),
        "excluded_fulfillment_lines": len(fractions) - len(known),
        "purchase_receipt_count": len(receipts), "purchase_receipt_value": receipt_value,
    }


def supplier_performance(orders, suppliers, as_of):
    names = {row["name"]: row["supplier_name"] for row in suppliers}
    results = []
    for supplier, cohort in sorted(group(orders, lambda row: row["supplier"]).items()):
        on_time = first_on_time = 0
        eligible = first_eligible = matured = matured_on_time = 0
        first_leads, completed_leads = [], []
        order_deliveries = []
        split_lines = 0
        for order in cohort:
            deliveries = order["deliveries"]
            first_order = min((row["first"] for row in deliveries if row["first"] is not None), default=None)
            completed_order = (max(row["completed"] for row in deliveries)
                               if deliveries and all(row["completed"] is not None for row in deliveries) else None)
            order_deliveries.append({"purchase_order": order["name"], "first_delivery_date": first_order,
                                     "completion_date": completed_order})
            for row in deliveries:
                first, completion = row["first"], row["completed"]
                due = row["line"]["schedule_date"] or order["schedule_date"]
                if first is not None and first >= order["transaction_date"]:
                    first_leads.append((first - order["transaction_date"]).days)
                if completion is not None and completion >= order["transaction_date"]:
                    completed_leads.append((completion - order["transaction_date"]).days)
                split_lines += first is not None and completion is not None and first < completion
                if due is None or outstanding_line(row) is None:
                    continue
                if first is not None:
                    first_eligible += 1
                    first_on_time += first <= due
                if completion is not None:
                    eligible += 1
                    on_time += completion <= due
                if due <= as_of and (status(order) not in TERMINAL or completion is not None):
                    matured += 1
                    matured_on_time += completion is not None and completion <= due
        results.append({
            "supplier": supplier, "supplier_name": names.get(supplier), "order_count": len(cohort),
            "supplier_purchase_spend": sum_complete(order["value"] for order in cohort),
            "supplier_on_time_delivery_rate": ratio(on_time, eligible),
            "average_supplier_lead_time": mean(completed_leads),
            "supplier_reliability_score": ratio(matured_on_time, matured),
            "supplier_delivery_performance": {
                "completed_orders": sum(row["completion_date"] is not None for row in order_deliveries),
                "orders": sorted(order_deliveries, key=lambda row: row["purchase_order"]),
                "completed_lines_with_due_date": eligible,
                "on_time_completed_lines": on_time, "first_deliveries_with_due_date": first_eligible,
                "first_deliveries_on_time": first_on_time, "first_delivery_on_time_rate": ratio(first_on_time, first_eligible),
                "first_delivery_average_days": mean(first_leads), "first_delivery_lead_samples": len(first_leads),
                "completion_lead_samples": len(completed_leads), "lines_completed_after_first_delivery": split_lines,
                "matured_lines": matured, "on_time_matured_lines": matured_on_time,
            },
        })
    return results
