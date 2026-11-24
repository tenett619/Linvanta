"""Normalize typed fields and validate the operational relationships."""

from collections import defaultdict
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation, localcontext

from .schema import CHILD, FACT, MASTER, TABLES

ZERO = Decimal(0)
STATUS = {0, 1, 2}


class QualityError(Exception):
    """A failed publication check with a sanitized description."""


def require(condition, message):
    if not condition:
        raise QualityError(message)


def convert(value, kind):
    if value is None or value == "":
        return None
    if kind == "VARCHAR" and isinstance(value, str):
        return value
    if kind == "DECIMAL(24,9)" and type(value) in (str, int, Decimal):
        number = Decimal(value)
        with localcontext() as context:
            context.prec = 32
            if number.is_finite() and abs(number) < 10**15 and number == number.quantize(Decimal("0.000000001")):
                return number
    if kind == "INTEGER" and type(value) is int and -(2**31) <= value < 2**31:
        return value
    if isinstance(value, str):
        if kind == "DATE":
            return date.fromisoformat(value)
        if kind in ("TIME", "TIMESTAMP"):
            if kind == "TIME":
                # Frappe may serialize a timedelta's seconds without zero padding.
                clock, dot, fraction = value.partition(".")
                value = ":".join(part.zfill(2) for part in clock.split(":")) + dot + fraction
            result = (time if kind == "TIME" else datetime).fromisoformat(value)
            if result.tzinfo is None:
                return result
    raise ValueError("unexpected source value")


def normalize(source, table):
    row = {}
    for name, kind in TABLES[table].items():
        try:
            row[name] = convert(source.get(name), kind)
        except (ValueError, InvalidOperation, OverflowError):
            raise QualityError(f"{table}.{name}: invalid or out-of-precision value") from None
    require(row["name"] and row["docstatus"] in STATUS and row["creation"] and row["modified"],
            f"{table}: missing identity, timestamps or invalid docstatus")
    return row


def visible_master(doc, company):
    if doc.get("restrict_to_companies") != 1:
        return True
    entries = doc.get("allowed_companies")
    require(isinstance(entries, list) and all(isinstance(row, dict) and row.get("company") for row in entries),
            "Company-restricted master has invalid allowed_companies")
    return any(row["company"] == company for row in entries)


def transform(documents, company, *, verify_lab=False):
    tables = {table: {} for table in TABLES}
    counts = {}

    def add(source, table):
        row = normalize(source, table)
        require(row["name"] not in tables[table], f"{table}: duplicate document identifier")
        tables[table][row["name"]] = row

    for dt, (table, _) in (MASTER | FACT).items():
        rows = documents[dt]
        counts[dt] = [len(rows), 0]
        for doc in rows:
            if dt in ("Item", "Supplier") and not visible_master(doc, company):
                continue
            add(doc, table)
            counts[dt][1] += 1
            if dt in CHILD:
                child_type, child_table, _ = CHILD[dt]
                count = counts.setdefault(child_type, [0, 0])
                children = doc.get("items")
                require(isinstance(children, list), f"{dt}: missing items collection")
                indexes = set()
                for child in children:
                    require(isinstance(child, dict), f"{child_type}: invalid child row")
                    idx = child.get("idx")
                    require(child.get("doctype") == child_type and child.get("parent") == doc["name"]
                            and child.get("parenttype") == dt and child.get("parentfield") == "items"
                            and child.get("docstatus") == doc["docstatus"] and type(idx) is int
                            and idx > 0 and idx not in indexes, f"{child_type}: invalid parent, status or index")
                    indexes.add(idx)
                    add(child, child_table)
                    count[0] += 1
                    count[1] += 1
    for child_type, _, _ in CHILD.values():
        counts.setdefault(child_type, [0, 0])
    checks = validate(tables, company)
    if verify_lab:
        checks.update(lab_checks(tables, checks))
    return tables, counts, checks


def validate(t, company):
    def ref(table, key, label, *, optional=False):
        if key is None and optional:
            return None
        require(key in t[table], f"{label}: missing {table} reference")
        return t[table][key]

    def required(row, columns, table):
        require(all(row[key] is not None for key in columns.split()), f"{table}: missing required value")

    require(set(t["dim_company"]) == {company}, "Company scope mismatch")
    co = t["dim_company"][company]
    required(co, "default_currency", "dim_company")
    for table in ("dim_warehouse", "dim_account", *(table for table, _ in FACT.values())):
        require(all(row["company"] == company for row in t[table].values()), f"{table}: company scope mismatch")
    for row in t["dim_supplier"].values():
        ref("dim_supplier_group", row["supplier_group"], "Supplier")
    for row in t["dim_item"].values():
        ref("dim_item_group", row["item_group"], "Item")
        ref("dim_uom", row["stock_uom"], "Item")
    items = {row["item_code"]: row for row in t["dim_item"].values()}
    require(None not in items and len(items) == len(t["dim_item"]), "Item: missing or duplicate item_code")
    for table, field in (("dim_warehouse", "parent_warehouse"), ("dim_account", "parent_account"),
                         ("dim_item_group", "parent_item_group"), ("dim_supplier_group", "parent_supplier_group")):
        for row in t[table].values():
            ref(table, row[field], table, optional=True)
    for row in t["dim_warehouse"].values():
        ref("dim_account", row["account"], "Warehouse", optional=True)

    def stock_links(row, label, *warehouses):
        require(row["item_code"] in items, f"{label}: missing item reference")
        require(row["stock_uom"] == items[row["item_code"]]["stock_uom"], f"{label}: stock UOM mismatch")
        for key in warehouses:
            if row[key] is not None:
                ref("dim_warehouse", row[key], label)

    for table, dates in (("fact_purchase_orders", "transaction_date"), ("fact_purchase_receipts", "posting_date")):
        for row in t[table].values():
            ref("dim_supplier", row["supplier"], table)
            required(row, f"currency conversion_rate grand_total base_grand_total {dates}", table)
            require(row["conversion_rate"] > ZERO
                    and (row["currency"] != co["default_currency"] or row["conversion_rate"] == 1),
                    f"{table}: inconsistent currency or conversion rate")
    for row in t["fact_stock_entries"].values():
        required(row, "posting_date posting_time stock_entry_type", "Stock Entry")

    for _, table, _ in CHILD.values():
        for row in t[table].values():
            warehouse_cols = ("s_warehouse", "t_warehouse") if table == "fact_stock_entry_items" else ("warehouse",)
            stock_links(row, table, *warehouse_cols)
            if table == "fact_stock_entry_items":
                require(any(row[col] for col in warehouse_cols), "Stock Entry Detail: missing warehouses")
                required(row, "qty transfer_qty basic_rate basic_amount valuation_rate amount conversion_factor", table)
            else:
                required(row, "qty stock_qty rate amount net_amount base_net_amount conversion_factor", table)
            ref("dim_uom", row["uom"], table)
            ref("dim_account", row["expense_account"], table, optional=True)
            require(row["conversion_factor"] > ZERO, f"{table}: invalid conversion factor")
    linked = 0
    for row in t["fact_purchase_receipt_items"].values():
        if row["purchase_order"] is None and row["purchase_order_item"] is None:
            continue
        po = ref("fact_purchase_orders", row["purchase_order"], "Purchase Receipt Item")
        child = ref("fact_purchase_order_items", row["purchase_order_item"], "Purchase Receipt Item")
        receipt = t["fact_purchase_receipts"][row["parent"]]
        require(child["parent"] == po["name"] and child["item_code"] == row["item_code"]
                and receipt["supplier"] == po["supplier"], "Purchase Receipt Item: inconsistent PO parent or item")
        linked += 1

    vouchers = {dt: (FACT[dt][0], columns[1]) for dt, columns in CHILD.items()}
    ledger_positions = defaultdict(list)
    stock_values = defaultdict(Decimal)
    for row in t["fact_stock_ledger_entries"].values():
        required(row, "warehouse posting_date posting_time posting_datetime actual_qty qty_after_transaction "
                      "stock_value stock_value_difference is_cancelled", "Stock Ledger Entry")
        stock_links(row, "Stock Ledger Entry", "warehouse")
        require(row["voucher_type"] in ("Purchase Receipt", "Stock Entry"), "Stock Ledger Entry: unsupported voucher type")
        header, child_table = vouchers[row["voucher_type"]]
        voucher = ref(header, row["voucher_no"], "Stock Ledger Entry")
        child = ref(child_table, row["voucher_detail_no"], "Stock Ledger Entry")
        warehouses = ([child["warehouse"]] if child_table == "fact_purchase_receipt_items"
                      else [child["s_warehouse"], child["t_warehouse"]])
        require(row["is_cancelled"] in (0, 1) and voucher["docstatus"] in (1, 2)
                and child["parent"] == voucher["name"] and child["item_code"] == row["item_code"]
                and row["warehouse"] in warehouses, "Stock Ledger Entry: inconsistent voucher, status, item or warehouse")
        if not row["is_cancelled"]:
            require(voucher["docstatus"] == 1, "Stock Ledger Entry: active row has unsubmitted voucher")
            ledger_positions[row["item_code"], row["warehouse"]].append(row)
            stock_values[row["voucher_type"], row["voucher_no"]] += row["stock_value_difference"]

    bins = {}
    for row in t["fact_inventory_snapshots"].values():
        required(row, "warehouse actual_qty projected_qty reserved_stock stock_value valuation_rate", "Bin")
        stock_links(row, "Bin", "warehouse")
        key = (row["item_code"], row["warehouse"])
        require(key not in bins, "Bin: duplicate SKU and warehouse")
        bins[key] = row
    require(ledger_positions.keys() <= bins.keys(), "Stock Ledger Entry: position missing from Bin")
    for key, row in bins.items():
        latest = max(ledger_positions[key], key=lambda r: (r["posting_datetime"], r["creation"], r["name"]), default=None)
        quantity, value = (latest["qty_after_transaction"], latest["stock_value"]) if latest else (ZERO, ZERO)
        require((quantity, value) == (row["actual_qty"], row["stock_value"]), "Bin: quantity or value differs from latest ledger")

    gl = defaultdict(lambda: [ZERO, ZERO])
    for row in t["fact_gl_entries"].values():
        required(row, "posting_date debit credit is_cancelled account_currency", "GL Entry")
        account = ref("dim_account", row["account"], "GL Entry")
        require(row["account_currency"] == account["account_currency"], "GL Entry: account currency mismatch")
        require(row["is_cancelled"] in (0, 1) and row["voucher_type"] in vouchers,
                "GL Entry: unsupported voucher or cancellation status")
        voucher = ref(vouchers[row["voucher_type"]][0], row["voucher_no"], "GL Entry")
        require(voucher["docstatus"] in (1, 2), "GL Entry: voucher is a draft")
        require(row["debit"] >= ZERO and row["credit"] >= ZERO
                and not (row["debit"] and row["credit"]), "GL Entry: invalid debit/credit")
        if not row["is_cancelled"]:
            require(voucher["docstatus"] == 1, "GL Entry: active row has unsubmitted voucher")
            totals = gl[row["voucher_type"], row["voucher_no"]]
            totals[0] += row["debit"]
            totals[1] += row["credit"]
    require(all(debit == credit for debit, credit in gl.values()), "GL Entry: unbalanced active voucher")
    return {
        "relationship_validation": "All supported parent, company, item, warehouse, UOM, voucher and account references passed",
        "purchase_receipt_po_links": str(linked),
        "inventory_positions": str(len(bins)),
        "inventory_value": str(sum((row["stock_value"] for row in bins.values()), ZERO)),
        "currency": co["default_currency"],
        "balanced_gl_vouchers": str(len(gl)),
        "gl_total_debit": str(sum((debit for debit, _ in gl.values()), ZERO)),
        "gl_total_credit": str(sum((credit for _, credit in gl.values()), ZERO)),
        "active_stock_ledger_rows": str(sum(map(len, ledger_positions.values()))),
        "active_gl_rows": str(sum(row["is_cancelled"] == 0 for row in t["fact_gl_entries"].values())),
        "transfers_without_gl": str(sum(
            row["docstatus"] == 1 and row["stock_entry_type"] == "Material Transfer"
            and ("Stock Entry", row["name"]) in stock_values
            and stock_values["Stock Entry", row["name"]] == ZERO
            and ("Stock Entry", row["name"]) not in gl
            for row in t["fact_stock_entries"].values()
        )),
    }


def lab_checks(t, checks):
    expected = {
        "dim_supplier": 5, "dim_item": 15, "fact_purchase_orders": 30,
        "fact_purchase_order_items": 30, "fact_purchase_receipts": 24, "fact_purchase_receipt_items": 24,
        "fact_stock_entries": 6, "fact_stock_entry_items": 6,
        "fact_stock_ledger_entries": 33, "fact_gl_entries": 54, "fact_inventory_snapshots": 18,
    }
    for table, count in expected.items():
        actual = len(t[table])
        require(actual == count, f"Lab reconciliation: {table} expected {count}, found {actual}")
    for key, value in {
        "purchase_receipt_po_links": 24, "active_stock_ledger_rows": 33, "active_gl_rows": 54,
        "transfers_without_gl": 3, "inventory_value": "21077.10", "gl_total_debit": "32695.10",
        "balanced_gl_vouchers": 27,
    }.items():
        require(Decimal(checks[key]) == Decimal(value), f"Lab reconciliation: {key} differs from verified baseline")
    require(checks["currency"] == "USD", "Lab reconciliation: expected USD")
    panel = [row for row in t["fact_inventory_snapshots"].values() if row["item_code"] == "LNV-TEST-SKU-PANEL"
             and row["warehouse"] == "Finished Goods - LTC"]
    require(len(panel) == 1 and panel[0]["actual_qty"] == panel[0]["stock_value"] == ZERO,
            "Lab reconciliation: PANEL ending balance differs")
    company, = t["dim_company"].values()
    inventory = company["default_inventory_account"]
    accrual = company["stock_received_but_not_billed"]
    adjustment = company["stock_adjustment_account"]
    require(all(account in t["dim_account"] for account in (inventory, accrual, adjustment)),
            "Lab reconciliation: missing posting accounts")
    ledger = defaultdict(list)
    gl = defaultdict(list)
    for row in t["fact_stock_ledger_entries"].values():
        ledger[row["voucher_type"], row["voucher_no"]].append(row)
    for row in t["fact_gl_entries"].values():
        gl[row["voucher_type"], row["voucher_no"]].append(row)
    for dt in CHILD:
        for row in t[FACT[dt][0]].values():
            require(row["docstatus"] == 1, "Lab reconciliation: seed voucher is not submitted")
            if dt == "Purchase Order":
                continue
            key = dt, row["name"]
            if dt == "Purchase Receipt":
                expected_value = row["base_grand_total"]
                counterpart = accrual
                require(expected_value > ZERO and row["total_taxes_and_charges"] == ZERO,
                        "Lab reconciliation: unexpected receipt amount or tax")
                require(len(ledger[key]) == 1, "Lab reconciliation: receipt must have one ledger leg")
            elif row["stock_entry_type"] == "Material Transfer":
                legs = ledger[key]
                require(len(legs) == 2 and legs[0]["warehouse"] != legs[1]["warehouse"]
                        and legs[0]["actual_qty"] == -legs[1]["actual_qty"]
                        and legs[0]["stock_value_difference"] == -legs[1]["stock_value_difference"]
                        and not gl[key], "Lab reconciliation: inconsistent same-account transfer")
                continue
            else:
                require(row["stock_entry_type"] == "Material Issue" and len(ledger[key]) == 1,
                        "Lab reconciliation: unexpected stock movement")
                expected_value = -row["total_outgoing_value"]
                counterpart = adjustment
            require(ledger[key][0]["stock_value_difference"] == expected_value,
                    "Lab reconciliation: stock ledger differs from voucher value")
            actual_gl = sorted((r["account"], r["debit"], r["credit"]) for r in gl[key])
            expected_gl = [(inventory, max(expected_value, ZERO), max(-expected_value, ZERO)),
                           (counterpart, max(-expected_value, ZERO), max(expected_value, ZERO))]
            require(actual_gl == sorted(expected_gl), "Lab reconciliation: voucher GL accounts or amounts differ")
    return {"lab_baseline": "All verified Linvanta test counts, voucher postings and PANEL balance matched"}
