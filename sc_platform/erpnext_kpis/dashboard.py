"""Dashboard detail and breakdowns over the same filtered KPI inputs."""

from collections import Counter

from .procurement import fulfillment, outstanding_line, price_variance, procurement, supplier_performance
from .rules import group, sum_complete


def details(data, filters, as_of, orders, receipts, receipt_lines, po_lines, financial):
    lines = []
    for order in sorted(orders, key=lambda row: (row["transaction_date"], row["name"]), reverse=True):
        for delivery in sorted(order["deliveries"], key=lambda row: row["line"]["name"]):
            line = delivery["line"]
            lines.append({
                "id": line["name"], "po": order["name"], "supplier": order["supplier"], "date": order["transaction_date"],
                "item": line["item_code"], "warehouse": line["warehouse"], "uom": line["stock_uom"],
                "ordered": delivery["ordered"], "received": delivery["received"],
                "outstanding": outstanding_line(delivery), "rate": line["base_rate"], "rate_uom": line["uom"],
                "value": line["base_net_amount"], "status": order["status"],
            })
    spend = [{"item": item, "value": sum_complete(row["value"] for row in rows)}
             for item, rows in sorted(group(lines, lambda row: row["item"]).items())]
    statuses = Counter(order["status"] or "Unknown" for order in orders)
    supplier_orders = group(orders, lambda row: row["supplier"])
    supplier_receipts = group(receipts, lambda row: row["supplier"])
    receipt_headers = {row["name"]: row for row in receipts}
    by_supplier = group(receipt_lines, lambda row: receipt_headers[row["parent"]]["supplier"])
    supplier_metrics = {}
    for supplier in sorted(supplier_orders.keys() | supplier_receipts.keys()):
        cohort = supplier_orders[supplier]
        _, value = fulfillment(cohort, as_of)
        supplier_metrics[supplier] = procurement(
            cohort, supplier_receipts[supplier], by_supplier[supplier], po_lines, value, line_filtered=filters.line_filtered,
        )
    price_rows = []
    for row in sorted(receipt_lines, key=lambda r: (r["posting_date"], r["name"])):
        po = po_lines.get(row["purchase_order_item"])
        variance = price_variance([row], po_lines)["value"]
        price_rows.append({
            "id": row["name"], "receipt": row["parent"], "date": row["posting_date"], "po": row["purchase_order"],
            "supplier": receipt_headers[row["parent"]]["supplier"], "item": row["item_code"], "uom": row["stock_uom"],
            "qty": row["stock_qty"], "value": row["base_net_amount"], "variance": variance,
            "po_rate": po["base_rate"] / po["conversion_factor"] if variance is not None else None,
            "receipt_rate": row["base_rate"] / row["conversion_factor"]
            if row["base_rate"] is not None and row["conversion_factor"] and row["conversion_factor"] > 0 else None,
        })
    items = {row["item_code"]: row for row in data["dim_item"]}
    inventory = [
        dict(row, description=items.get(row["item_code"], {}).get("item_name"),
             item_group=items.get(row["item_code"], {}).get("item_group"))
        for row in data["fact_inventory_snapshots"] if not filters.supplier and filters.line(row)
    ]
    eligible_gl = {(row["voucher_type"], row["voucher_no"]) for row in financial["voucher_level_accounting_balance"]}
    gl = [row for row in data["fact_gl_entries"] if (row["voucher_type"], row["voucher_no"]) in eligible_gl
          and filters.includes(row["posting_date"])]
    return {
        "purchase_orders": lines, "spend_by_item": spend, "status_counts": dict(sorted(statuses.items())),
        "receipt_lines": price_rows, "supplier_metrics": supplier_metrics, "supplier_names": {row["name"]: row["supplier_name"] for row in data["dim_supplier"]},
        "overall_delivery": supplier_performance([dict(row, supplier="") for row in orders], [], as_of),
        "inventory": sorted(inventory, key=lambda row: (row["item_code"], row["warehouse"])),
        "gl": sorted(gl, key=lambda row: (row["posting_date"], row["voucher_no"], row["name"])),
    }
