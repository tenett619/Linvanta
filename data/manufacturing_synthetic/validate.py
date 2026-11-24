"""Reconcile published synthetic CSVs independently of the generator."""

import argparse
from collections import Counter, defaultdict, deque
import csv
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

D = Decimal
REQUIRED = {
    "items", "suppliers", "warehouses", "customers", "boms", "bom_lines", "opening_stock",
    "sales_orders", "sales_lines", "purchase_orders", "purchase_lines", "purchase_receipts", "receipt_lines",
    "work_orders", "work_order_materials", "manufacturing_entries", "manufacturing_lines", "delivery_notes",
    "delivery_lines", "inventory_movements", "stock_allocations", "supplier_lead_times", "sales_reconciliation",
    "weekly_demand", "weekly_fulfillment", "weekly_consumption", "ending_inventory",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def index(rows, field):
    groups = defaultdict(list)
    for row in rows:
        groups[row[field]].append(row)
    return groups


def validate(directory):
    directory = Path(directory)
    config = json.loads((directory / "config.json").read_text())
    with_manifest = directory / "manifest.json"
    if with_manifest.exists():
        manifest = json.loads(with_manifest.read_text())
        expected_files = {f"{name}.csv" for name in REQUIRED} | {"config.json", "quality_report.json"}
        require(set(manifest["files"]) == expected_files, "Manifest coverage")
        require(manifest["classification"] == config["classification"] == "SYNTHETIC"
                and manifest["dataset_id"] == config["dataset_id"] and manifest["seed"] == config["seed"]
                and manifest["erpnext_import_status"] == "NOT_IMPORTED", "Manifest provenance")
        for name, info in manifest["files"].items():
            require(sha256((directory / name).read_bytes()).hexdigest() == info["sha256"], f"Checksum {name}")

    tables = {}
    for path in sorted(directory.glob("*.csv")):
        by_id = {}
        with path.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                identifier = row["id"]
                require(identifier.startswith(config["dataset_id"] + "-") and row["classification"] == "SYNTHETIC",
                        f"Classification or namespace: {path.name}/{identifier}")
                require(identifier not in by_id, f"Duplicate ID in {path.name}: {identifier}")
                by_id[identifier] = row
        tables[path.stem] = by_id
        if with_manifest.exists():
            require(len(by_id) == manifest["files"][path.name]["rows"], f"Manifest row count {path.name}")
    require(set(tables) == REQUIRED, "Missing or unexpected tables")
    counts = {table: len(rows) for table, rows in tables.items()}
    expected = {"items": 40, "suppliers": 5, "warehouses": 2, "customers": 1, "boms": 10,
                "sales_orders": 104, "sales_lines": 1040, "purchase_orders": 240, "purchase_receipts": 252,
                "work_orders": 520, "weekly_demand": 1040, "weekly_fulfillment": 1040, "weekly_consumption": 3120}
    require(all(counts[name] == value for name, value in expected.items()), "Target counts")

    start = date.fromisoformat(config["start_week"])
    end = start + timedelta(days=config["weeks"] * 7 - 1)
    start_text, end_text = str(start), str(end)
    items, warehouses = tables["items"], tables["warehouses"]
    finished = {sku for sku, row in items.items() if row["item_type"] == "finished_good"}
    raw = {sku for sku, row in items.items() if row["item_type"] == "raw_material"}
    require(len(finished) == 10 and len(raw) == 30 and not finished & raw and finished | raw == set(items),
            "Synthetic item types")
    for sku, row in items.items():
        require(warehouses[row["warehouse_id"]]["role"] == row["item_type"].replace("finished_good", "finished_goods"),
                f"Item warehouse role {sku}")
        require((sku in raw and row["supplier_id"] in tables["suppliers"])
                or (sku in finished and not row["supplier_id"]), f"Item supplier scope {sku}")
        require(D(row["valuation_rate_usd"]) > 0, f"Item valuation {sku}")

    def stock_key(row):
        item = items[row["sku"]]
        require(row["stock_uom"] == item["stock_uom"], f"UOM mismatch {row['id']}")
        if "warehouse_id" in row:
            require(row["warehouse_id"] == item["warehouse_id"], f"Warehouse mismatch {row['id']}")
        return row["sku"], item["warehouse_id"]

    def quantity(row, field="qty", *, zero=False, signed=False):
        stock_key(row)
        value = D(row[field])
        require(value.is_finite() and (signed or (value >= 0 if zero else value > 0)), f"Invalid quantity {row['id']}")
        step = D(1) if row["stock_uom"] == "Nos" else D(".001")
        require(value % step == 0, f"Quantity precision {row['id']}")
        return value

    def date_field(row, field, *, future=False):
        value = row[field]
        parsed = date.fromisoformat(value)
        require(value == str(parsed) and value >= start_text and (future or value <= end_text),
                f"Invalid date {row['id']}/{field}")
        return value

    def disruption_days(events, field, identity, when):
        week = (date.fromisoformat(when) - start).days // 7
        return sum(event["extra_days"] for event in config[events] if event[field] == identity
                   and event["start_week"] <= week < event["start_week"] + event["weeks"])

    def key_week(value, sku):
        parsed = date.fromisoformat(value)
        return str(parsed - timedelta(days=parsed.weekday())), sku

    recipes = index(tables["bom_lines"].values(), "bom_id")
    require(set(recipes) == set(tables["boms"]), "BOM child references")
    require({r["sku"] for r in tables["boms"].values()} == finished, "One BOM per finished SKU")
    require({r["sku"] for r in tables["bom_lines"].values()} == raw, "Raw item BOM coverage")
    for bom, rows in recipes.items():
        require(tables["boms"][bom]["output_qty"] == "1" and len({row["sku"] for row in rows}) == len(rows),
                f"BOM output or duplicate components {bom}")
        for row in rows:
            quantity(row)

    opening = tables["opening_stock"]
    require({stock_key(row) for row in opening.values()} == {(sku, item["warehouse_id"]) for sku, item in items.items()}
            and len(opening) == len(items), "Opening positions")
    for row in opening.values():
        require(date_field(row, "posting_date") == start_text and D(row["valuation_rate_usd"]) > 0, "Opening date/valuation")
        quantity(row)

    weeks = [str(start + timedelta(weeks=week)) for week in range(config["weeks"])]
    sales = tables["sales_orders"]
    require(sorted(row["order_date"] for row in sales.values()) == weeks, "Missing or duplicate sales-order weeks")
    sale_groups = index(tables["sales_lines"].values(), "order_id")
    require(set(sale_groups) == set(sales), "Sales line parent references")
    for identifier, order in sales.items():
        require(order["customer_id"] in tables["customers"]
                and date_field(order, "order_date") <= date_field(order, "requested_date"), f"Sales header {identifier}")
        lines = sale_groups[identifier]
        require({row["sku"] for row in lines} == finished and len(lines) == 10, f"Sales SKU coverage {identifier}")
        for row in lines:
            quantity(row)
            require(D(row["rate_usd"]) > 0, "Sales price")

    orders, receipts = tables["purchase_orders"], tables["purchase_receipts"]
    purchase_lines = tables["purchase_lines"]
    po_groups = index(purchase_lines.values(), "order_id")
    receipt_groups = index(tables["receipt_lines"].values(), "receipt_id")
    require(set(po_groups) == set(orders) and set(receipt_groups) == set(receipts), "Procurement parent references")
    for identifier, order in orders.items():
        require(order["supplier_id"] in tables["suppliers"] and order["currency"] == config["currency"]
                and date_field(order, "order_date") <= date_field(order, "promised_date", future=True), f"PO header {identifier}")
        supplier_index = int(order["supplier_id"].rsplit("-", 1)[-1])
        require(int(order["simulated_disruption_days"]) == disruption_days(
            "procurement_disruptions", "supplier_index", supplier_index, order["order_date"]),
            f"PO disruption provenance {identifier}")
        lines = po_groups[identifier]
        require(len(lines) == 3 and len({r["sku"] for r in lines}) == 3, f"PO SKU coverage {identifier}")
        for row in lines:
            quantity(row)
            require(items[row["sku"]]["supplier_id"] == order["supplier_id"] and row["promised_date"] == order["promised_date"]
                    and D(row["rate_usd"]) > 0, f"PO supplier, price or promise {row['id']}")
    arrivals = defaultdict(list)
    by_po = index(receipts.values(), "purchase_order_id")
    for identifier, receipt in receipts.items():
        order = orders[receipt["purchase_order_id"]]
        when = date_field(receipt, "posting_date")
        require(when >= order["order_date"], f"Receipt predates PO {identifier}")
        group = receipt_groups[identifier]
        require({r["purchase_line_id"] for r in group} == {r["id"] for r in po_groups[order["id"]]}
                and len(group) == len(po_groups[order["id"]]), f"Receipt line coverage {identifier}")
        for row in group:
            line = purchase_lines[row["purchase_line_id"]]
            require(line["order_id"] == order["id"] and stock_key(row) == stock_key(line), f"Receipt child link {row['id']}")
            arrivals[line["id"]].append((when, quantity(row)))
    lead = tables["supplier_lead_times"]
    require(set(lead) == set(purchase_lines), "Lead-time line coverage")
    final_leads, first_leads = [], []
    for identifier, line in purchase_lines.items():
        order, result = orders[line["order_id"]], lead[identifier]
        start_day = date.fromisoformat(order["order_date"])
        events = sorted(arrivals[identifier])
        received = sum(qty for _, qty in events)
        ordered = quantity(line)
        require((not events and received == 0) or received == ordered, f"Purchase quantity balance {identifier}")
        require((result["purchase_order_id"], result["supplier_id"], result["sku"], result["order_date"],
                 result["promised_date"], result["stock_uom"]) ==
                (order["id"], order["supplier_id"], line["sku"], order["order_date"], line["promised_date"], line["stock_uom"]),
                f"Lead-time source linkage {identifier}")
        require((D(result["ordered_qty"]), D(result["received_qty"]), D(result["outstanding_qty"])) ==
                (ordered, received, ordered - received), f"Lead-time quantity balance {identifier}")
        require(int(result["planned_days"]) == (date.fromisoformat(line["promised_date"]) - start_day).days,
                f"Promised lead duration {identifier}")
        require(result["right_censored"] == ("no" if events else "yes"), f"Lead-time censoring {identifier}")
        for field, value in (("first", events[0][0] if events else ""), ("final", events[-1][0] if events else "")):
            computed = (date.fromisoformat(value) - start_day).days if value else ""
            require(result[f"{field}_receipt"] == value and result[f"{field}_days"] == str(computed),
                    f"Lead-time calculation {field}/{identifier}")
            if value:
                (first_leads if field == "first" else final_leads).append(computed)
    open_pos = set(orders) - set(by_po)
    require(len(open_pos) == config["open_purchase_orders"], "Open purchase orders")
    split_count = sum(len(rows) == 2 for rows in by_po.values())
    require(split_count == config["split_purchase_orders"], "Split purchase orders")
    for po, rows in by_po.items():
        rows.sort(key=lambda row: row["sequence"])
        require([row["sequence"] for row in rows] in (["1"], ["1", "2"])
                and (len(rows) == 1 or rows[0]["posting_date"] < rows[1]["posting_date"]), f"Receipt order {po}")

    work = tables["work_orders"]
    entries = tables["manufacturing_entries"]
    wo_materials = index(tables["work_order_materials"].values(), "work_order_id")
    entry_groups = index(tables["manufacturing_lines"].values(), "entry_id")
    entries_by_work = index(entries.values(), "work_order_id")
    require(set(wo_materials) == set(work) and set(entries_by_work) <= set(work)
            and set(entry_groups) == set(entries), "Production parent references")
    completed = late_jobs = 0
    for identifier, job in work.items():
        bom = tables["boms"][job["bom_id"]]
        sale = tables["sales_lines"][job["planning_sales_line_id"]]
        require(job["sku"] == bom["sku"] == sale["sku"] and job["planned_stock_uom"] == bom["stock_uom"]
                and job["start_date"] == sales[sale["order_id"]]["order_date"]
                and date_field(job, "start_date") <= date_field(job, "planned_finish"),
                f"Work order planning link {identifier}")
        require(warehouses[job["source_warehouse_id"]]["role"] == "raw_material"
                and job["target_warehouse_id"] == stock_key(sale)[1], f"Work order warehouses {identifier}")
        require(int(job["simulated_disruption_days"]) == disruption_days(
            "production_disruptions", "family_index", int(items[job["sku"]]["family"]), job["start_date"]),
            f"Production disruption provenance {identifier}")
        planned = int(job["planned_qty"])
        require(planned > 0, f"Work order planned quantity {identifier}")
        parts = {r["id"]: r for r in recipes[bom["id"]]}
        material = wo_materials[identifier]
        require({r["bom_line_id"] for r in material} == set(parts) and len(material) == len(parts),
                f"Planned BOM coverage {identifier}")
        for row in material:
            part = parts[row["bom_line_id"]]
            require(stock_key(row) == stock_key(part) and quantity(row) == D(part["qty"]) * planned,
                    f"Planned BOM quantity {row['id']}")
        generated = entries_by_work[identifier]
        if not generated:
            require(job["status"] == "open" and not job["completion_date"] and D(job["completed_qty"]) == 0,
                    f"Open work order completion {identifier}")
            continue
        require(len(generated) == 1 and job["status"] == "completed", f"Work order status {identifier}")
        entry = generated[0]
        require(entry["purpose"] == "Manufacture" and job["completion_date"] == date_field(entry, "posting_date")
                and job["completion_date"] >= job["planned_finish"]
                and D(job["completed_qty"]) == D(entry["output_qty"]) == planned, f"Work order completion {identifier}")
        completed += 1
        late_jobs += job["completion_date"] > job["planned_finish"]
        lines = entry_groups[entry["id"]]
        made = [row for row in lines if row["role"] == "produce"]
        consumed = [row for row in lines if row["role"] == "consume"]
        require(len(lines) == len(parts) + 1 and len(made) == 1
                and made[0]["sku"] == job["sku"] and not made[0]["bom_line_id"]
                and quantity(made[0]) == planned and {r["bom_line_id"] for r in consumed} == set(parts),
                f"Manufacturing output or coverage {entry['id']}")
        for row in consumed:
            part = parts[row["bom_line_id"]]
            require(stock_key(row) == stock_key(part) and quantity(row) == D(part["qty"]) * planned,
                    f"Manufacturing BOM consumption {row['id']}")

    shipped, shipped_same_week, deliveries_by_sale = Counter(), Counter(), Counter()
    deliveries = tables["delivery_notes"]
    delivery_groups = index(tables["delivery_lines"].values(), "delivery_id")
    require(set(delivery_groups) == set(deliveries), "Delivery parent coverage")
    weekly_delivered = Counter()
    for identifier, note in deliveries.items():
        when = date_field(note, "posting_date")
        for row in delivery_groups[identifier]:
            sale = tables["sales_lines"][row["sales_line_id"]]
            parent = sales[row["sales_order_id"]]
            require(sale["order_id"] == parent["id"] and parent["customer_id"] == note["customer_id"]
                    and when >= parent["order_date"] and stock_key(row) == stock_key(sale), f"Delivery linkage {row['id']}")
            qty = quantity(row)
            shipped[sale["id"]] += qty
            deliveries_by_sale[sale["id"]] += 1
            weekly_delivered[key_week(when, sale["sku"])] += qty
            if key_week(when, sale["sku"])[0] == parent["order_date"]:
                shipped_same_week[sale["id"]] += qty
    require(set(tables["sales_reconciliation"]) == set(tables["sales_lines"]), "Sales reconciliation coverage")
    for identifier, row in tables["sales_reconciliation"].items():
        line = tables["sales_lines"][identifier]
        ordered = quantity(line)
        require(stock_key(row) == stock_key(line)
                and (D(row["ordered_qty"]), D(row["fulfilled_qty"]), D(row["outstanding_qty"]))
                == (ordered, shipped[identifier], ordered - shipped[identifier])
                and ordered >= shipped[identifier], f"Sales reconciliation {identifier}")

    movement_sources = {}
    for table, kind, parent_field, parent_table, sign in (
        ("opening_stock", "opening", "opening_id", "opening_stock", 1),
        ("receipt_lines", "purchase_receipt", "receipt_id", "purchase_receipts", 1),
        ("delivery_lines", "delivery", "delivery_id", "delivery_notes", -1),
        ("manufacturing_lines", "manufacturing", "entry_id", "manufacturing_entries", 1),
    ):
        for identifier, row in tables[table].items():
            actual_kind = kind
            direction = sign
            if kind == "manufacturing":
                actual_kind = "manufacturing_output" if row["role"] == "produce" else "manufacturing_consumption"
                direction = 1 if row["role"] == "produce" else -1
            source = row[parent_field]
            when = row["posting_date"] if kind == "opening" else tables[parent_table][source]["posting_date"]
            require(identifier not in movement_sources, f"Duplicate movement source {identifier}")
            movement_sources[identifier] = (actual_kind, source, when, stock_key(row), quantity(row) * direction)

    allocations = index(tables["stock_allocations"].values(), "outgoing_movement_id")
    balances = Counter()
    lots = defaultdict(deque)
    prior_date = start_text
    same_day_order = {"opening": 0, "purchase_receipt": 1, "manufacturing_consumption": 2,
                      "manufacturing_output": 2, "delivery": 3}
    prior_priority = 0
    seen_sources = set()
    weekly_consumed, weekly_produced = Counter(), Counter()
    for identifier, row in tables["inventory_movements"].items():
        when, kind, qty = date_field(row, "posting_date"), row["event_type"], quantity(row, "qty_delta", signed=True)
        priority = same_day_order[kind]
        key = stock_key(row)
        source = row["source_line_id"]
        require(source not in seen_sources and movement_sources[source] == (kind, row["source_id"], when, key, qty),
                f"Movement trace {identifier}")
        seen_sources.add(source)
        require(when > prior_date or (when == prior_date and priority >= prior_priority), f"Movement order {identifier}")
        prior_date, prior_priority = when, priority
        balances[key] += qty
        require(balances[key] >= 0 and balances[key] == D(row["stock_after"]), f"Movement balance {identifier}")
        linked = allocations.pop(identifier, [])
        if qty > 0:
            require(not linked, f"Allocation to incoming movement {identifier}")
            lots[key].append((identifier, qty))
        else:
            remaining = -qty
            for link in linked:
                require(bool(lots[key]) and link["stock_uom"] == row["stock_uom"], f"Allocation lot/UOM {link['id']}")
                incoming, available = lots[key].popleft()
                used = min(available, remaining)
                require(used > 0 and link["source_movement_id"] == incoming and D(link["qty"]) == used,
                        f"FIFO allocation {link['id']}")
                if available > used:
                    lots[key].appendleft((incoming, available - used))
                remaining -= used
            require(remaining == 0, f"Unallocated withdrawal {identifier}")
        if kind == "manufacturing_output":
            weekly_produced[key_week(when, row["sku"])] += qty
        if kind == "manufacturing_consumption":
            weekly_consumed[key_week(when, row["sku"])] -= qty
    require(seen_sources == set(movement_sources) and not allocations, "Movement/lot coverage")
    ending = tables["ending_inventory"].values()
    require(len(ending) == len(balances) and all(row["as_of"] == end_text for row in ending)
            and {stock_key(row): quantity(row, zero=True) for row in ending} == balances,
            "Ending inventory reconciliation")

    timed_sales = {(sales[row["order_id"]]["order_date"], row["sku"]): row for row in tables["sales_lines"].values()}
    for name, skus in (("weekly_demand", finished), ("weekly_fulfillment", finished), ("weekly_consumption", raw)):
        rows = tables[name].values()
        require({(row["week_start"], row["sku"]) for row in rows} == {(week, sku) for week in weeks for sku in skus},
                f"Complete weekly grid {name}")
        for row in rows:
            key = row["week_start"], row["sku"]
            if name == "weekly_consumption":
                require(quantity(row, "consumed_qty", zero=True) == weekly_consumed[key], f"Weekly issue total {key}")
                continue
            sale = timed_sales[key]
            require(row["sales_line_id"] == sale["id"], f"Weekly sales trace {key}")
            if name == "weekly_demand":
                require(quantity(row, "ordered_qty") == quantity(sale), f"Weekly demand total {key}")
            else:
                require((quantity(row, "delivered_qty", zero=True), quantity(row, "produced_qty", zero=True),
                         quantity(row, "same_week_fulfilled_qty", zero=True), quantity(row, "same_week_unmet_qty", zero=True)) ==
                        (weekly_delivered[key], weekly_produced[key], shipped_same_week[sale["id"]],
                         quantity(sale) - shipped_same_week[sale["id"]]), f"Weekly fulfillment totals {key}")

    demand_units = sum(int(row["qty"]) for row in tables["sales_lines"].values())
    delivered_units = int(sum(shipped.values()))
    unmet_weeks = sum(D(row["same_week_unmet_qty"]) > 0 for row in tables["weekly_fulfillment"].values())
    split_sales = sum(count > 1 for count in deliveries_by_sale.values())
    supplier_disruptions = sum(int(row["simulated_disruption_days"]) > 0 for row in orders.values())
    production_disruptions = sum(int(row["simulated_disruption_days"]) > 0 for row in work.values())
    require(first_leads and len(set(first_leads)) >= 8 and split_count and open_pos and late_jobs and unmet_weeks
            and split_sales and supplier_disruptions and production_disruptions,
            "Scenario must have meaningful variability, delays and shortages")
    return {
        "classification": "SYNTHETIC", "result": "PASS", "record_counts": counts,
        "validation_checks": {
            "namespace_classification_and_unique_table_ids": "PASS",
            "required_tables_and_target_counts": "PASS",
            "parent_child_references_date_order_and_uom": "PASS",
            "BOM_planned_and_actual_quantities": "PASS",
            "purchase_receipt_and_censored_lead_reconciliation": "PASS",
            "sales_and_delivery_reconciliation": "PASS",
            "chronological_nonnegative_inventory_and_fifo_lot_trace": "PASS",
            "complete_and_separate_weekly_targets": "PASS",
        },
        "observations": {
            "finished_skus": len(finished), "raw_skus": len(raw), "weeks": len(weeks), "start": start_text, "end": end_text,
            "purchase_orders_with_simulated_disruption": supplier_disruptions,
            "work_orders_with_simulated_disruption": production_disruptions,
            "sales_lines_with_split_deliveries": split_sales,
            "completed_work_orders": completed, "open_work_orders": len(work) - completed,
            "completed_work_orders_after_schedule": late_jobs,
            "open_purchase_orders": len(open_pos), "split_purchase_orders": split_count,
            "first_receipt_lead_days_min": min(first_leads), "first_receipt_lead_days_max": max(first_leads),
            "final_receipt_lead_days_min": min(final_leads), "final_receipt_lead_days_max": max(final_leads),
            "booked_finished_units": demand_units, "delivered_finished_units": delivered_units,
            "open_finished_units": demand_units - delivered_units,
            "finished_sku_weeks_with_same_week_unmet_demand": unmet_weeks,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(validate(parser.parse_args().directory), indent=2, sort_keys=True))
