"""Current inventory, warehouse distribution and period movement KPIs."""

from .rules import ZERO, group, ratio, sum_complete


def quantities(rows):
    return [
        {"stock_uom": unit, "actual_stock_quantity": sum_complete(row["actual_qty"] for row in positions),
         "projected_stock_quantity": sum_complete(row["projected_qty"] for row in positions)}
        for unit, positions in sorted(group(rows, lambda row: row["stock_uom"]).items())
    ]


def unavailable(reason):
    return {"status": "unavailable", "value": None, "reason": reason}


def inventory_and_warehouse(data, filters):
    unsupported = "Supplier is unavailable at Bin and warehouse stock grain"
    rows = [] if filters.supplier else [row for row in data["fact_inventory_snapshots"] if filters.line(row)]
    total = sum_complete(row["stock_value"] for row in rows)
    distribution = []
    for warehouse, positions in sorted(group(rows, lambda row: row["warehouse"]).items()):
        value = sum_complete(row["stock_value"] for row in positions)
        distribution.append({"warehouse": warehouse, "stock_value": value, "positions": len(positions),
                             "value_share": ratio(value, total), "stock_distribution": quantities(positions)})
    inventory = {
        "status": "unavailable" if filters.supplier else "available",
        "reason": unsupported if filters.supplier else None,
        "total_inventory_value": None if filters.supplier else total,
        "position_count": None if filters.supplier else len(rows), "quantities_by_stock_uom": quantities(rows),
        "inventory_distribution_by_warehouse": distribution,
        "stock_value_by_item": [
            {"item": item, "stock_value": sum_complete(row["stock_value"] for row in positions)}
            for item, positions in sorted(group(rows, lambda row: row["item_code"]).items())
        ],
        "inventory_turnover": unavailable("Representative COGS or consumption and average inventory history are unavailable"),
        "days_of_inventory": unavailable("Representative daily consumption history is unavailable"),
    }
    movements = movement_summary(data, filters) if not filters.supplier else unavailable(unsupported)
    warehouse = {
        "status": inventory["status"], "reason": inventory["reason"],
        "inventory_value_by_warehouse": distribution,
        "warehouse_concentration": max(
            (entry["value_share"] for entry in distribution if entry["value_share"] is not None), default=None
        ) if total is not None and total > ZERO and all(entry["stock_value"] >= ZERO for entry in distribution) else None,
        "zero_stock_positions": None if filters.supplier else sum(row["actual_qty"] == ZERO for row in rows),
        "unknown_actual_positions": None if filters.supplier else sum(row["actual_qty"] is None for row in rows),
        "stock_movement_summary": movements,
    }
    return inventory, warehouse


def movement_summary(data, filters):
    entry_types = {row["name"]: row["stock_entry_type"] for row in data["fact_stock_entries"]}
    ledger = [row for row in data["fact_stock_ledger_entries"]
              if filters.includes(row["posting_date"]) and filters.line(row)]
    rows = []
    by_type = group(ledger, lambda row: (
        row["voucher_type"], entry_types.get(row["voucher_no"]) if row["voucher_type"] == "Stock Entry" else None,
    ))
    for (voucher_type, entry_type), legs in sorted(by_type.items(), key=lambda pair: (pair[0][0], pair[0][1] or "")):
        rows.append({
            "voucher_type": voucher_type, "stock_entry_type": entry_type, "ledger_rows": len(legs),
            "voucher_count": len({row["voucher_no"] for row in legs}),
            "stock_value_change": sum_complete(row["stock_value_difference"] for row in legs),
            "quantities": [
                {"stock_uom": unit, "inbound": sum_complete(None if row["actual_qty"] is None else max(ZERO, row["actual_qty"]) for row in lines),
                 "outbound": sum_complete(None if row["actual_qty"] is None else max(ZERO, -row["actual_qty"]) for row in lines)}
                for unit, lines in sorted(group(legs, lambda row: row["stock_uom"]).items())
            ],
        })
    return {"status": "available", "ledger_rows": len(ledger), "by_movement_type": rows}
