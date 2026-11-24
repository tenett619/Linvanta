"""Structured evidence from the existing purchase and inventory snapshot."""
from fractions import Fraction

from ..erpnext_kpis.procurement import outstanding_line
from ..erpnext_kpis.rules import TERMINAL, status


def coverage(total, returned, offset=0, *, unit, eligibility=None, **counts):
    return {
        "total": total, "returned": returned, "omitted": total - returned,
        "offset": offset, "next_offset": offset + returned if offset + returned < total else None,
        "unit": unit, "eligibility": eligibility, **counts,
    }


def supplier_rows(metrics, masters, supplier=None):
    by_supplier = {row["supplier"]: row for row in metrics}
    names = {row["name"]: row["supplier_name"] for row in masters}
    ids = (set(names) | by_supplier.keys()) if supplier is None else {supplier}
    rows = []
    for identity in sorted(ids):
        metric = by_supplier.get(identity, {})
        delivery = metric.get("supplier_delivery_performance", {})
        rows.append({
            "supplier": identity, "name": names.get(identity) or identity,
            "orders": metric.get("order_count", 0),
            "final_rate": metric.get("supplier_on_time_delivery_rate"),
            "final_on_time": delivery.get("on_time_completed_lines", 0),
            "final_samples": delivery.get("completed_lines_with_due_date", 0),
            "first_rate": delivery.get("first_delivery_on_time_rate"),
            "first_on_time": delivery.get("first_deliveries_on_time", 0),
            "first_samples": delivery.get("first_deliveries_with_due_date", 0),
            "reliability": metric.get("supplier_reliability_score"),
            "reliable_lines": delivery.get("on_time_matured_lines", 0),
            "matured_samples": delivery.get("matured_lines", 0),
            "lead_days": metric.get("average_supplier_lead_time"),
            "lead_samples": delivery.get("completion_lead_samples", 0),
        })
    rows.sort(key=lambda row: (row["final_rate"] is None, final_fraction(row) or Fraction(0), row["supplier"]))
    return rows


def final_fraction(row):
    return Fraction(row["final_on_time"], row["final_samples"]) if row["final_samples"] else None


def supplier_section(rows, offset, limit):
    eligible = [row for row in rows if row["final_samples"]]
    lowest = [row["supplier"] for row in eligible if final_fraction(row) == final_fraction(eligible[0])]
    if not lowest:
        summary = "No suppliers have eligible final deliveries in this scope."
    elif len(lowest) > 1:
        summary = "Supplier on time delivery rate (final), lowest (tie): " + ", ".join(lowest) + "."
    else:
        summary = "Supplier on time delivery rate (final), lowest: " + lowest[0] + "."
    page = rows[offset:offset + limit]
    counts = coverage(len(rows), len(page), offset, unit="suppliers",
                      eligible=len(eligible), ineligible=len(rows) - len(eligible),
                      eligibility="Final on-time delivery requires a completed PO line with a known due date. "
                                  "Each metric has its own denominator. Suppliers without eligible observations remain visible.")
    return {"kind": "suppliers", "summary": summary, "rows": page, "coverage": counts}


def open_lines(orders, inventory, as_of):
    bins = {(row["item_code"], row["warehouse"]): row for row in inventory}
    rows, unknown = [], 0
    for order in orders:
        if status(order) in TERMINAL:
            continue
        for delivery in order["deliveries"]:
            qty = outstanding_line(delivery)
            if qty is None:
                unknown += 1
                continue
            if qty <= 0:
                continue
            line = delivery["line"]
            due = line["schedule_date"] or order["schedule_date"]
            key = (line["item_code"], line["warehouse"])
            stock = bins.get(key) if all(key) else None
            actual = stock["actual_qty"] if stock else None
            reserved = stock["reserved_stock"] if stock else None
            unreserved = actual - reserved if actual is not None and reserved is not None else None
            rows.append({
                "po": order["name"], "line": line["name"], "supplier": order["supplier"],
                "sku": key[0], "warehouse": key[1], "due": due, "overdue": bool(due and due < as_of),
                "outstanding": qty, "order_uom": line["stock_uom"],
                "actual": actual, "unreserved": unreserved,
                "projected": stock["projected_qty"] if stock else None,
                "stock_uom": stock["stock_uom"] if stock else None,
                "zero_stock": actual == 0,
            })
    rows.sort(key=lambda row: (not row["zero_stock"], row["due"] is None, row["due"], row["po"], row["line"]))
    return rows, unknown


def rank_risks(lines, suppliers):
    profiles = {row["supplier"]: row for row in suppliers}
    eligible = {name: final_fraction(row) for name, row in profiles.items() if row["final_samples"]}
    lowest = min(eligible.values(), default=None)
    risks = []
    for row in lines:
        bottom = row["supplier"] in eligible and eligible[row["supplier"]] == lowest and lowest < 1
        if row["zero_stock"]:
            tier = 1
            reason = "Zero physical stock with an outstanding receipt."
            action = "Confirm the receipt date and check near-term requirements or alternate stock."
        elif row["overdue"]:
            tier = 2 if bottom else 3
            reason = ("Overdue receipt from a supplier in the lowest observed final on-time group."
                      if bottom else "Outstanding receipt past its scheduled date.")
            action = "Request a revised delivery date and assess affected orders."
        elif bottom:
            tier = 4
            reason = "Outstanding receipt from a supplier in the lowest observed final on-time group."
            action = "Confirm the delivery commitment with the supplier."
        else:
            continue
        profile = profiles.get(row["supplier"], {})
        risks.append(row | {"tier": tier, "reason": reason, "action": action,
                            "supplier_final_on_time": profile.get("final_on_time", 0),
                            "supplier_final_samples": profile.get("final_samples", 0)})
    risks.sort(key=lambda row: (row["tier"], row["due"] is None, row["due"], row["po"], row["line"]))
    return risks
