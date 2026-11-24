"""Read one published source/company snapshot in a DuckDB read transaction."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from ..erpnext_analytics.load import OUTPUT

TABLE_FIELDS = {
    "dim_company": "default_currency default_inventory_account stock_received_but_not_billed",
    "dim_supplier": "name supplier_name",
    "dim_item": "item_code item_name item_group stock_uom",
    "fact_purchase_orders": "name supplier status transaction_date schedule_date base_grand_total",
    "fact_purchase_order_items": "name parent item_code warehouse uom stock_uom schedule_date stock_qty base_net_amount base_rate conversion_factor",
    "fact_purchase_receipts": "name supplier posting_date base_grand_total",
    "fact_purchase_receipt_items": "name parent purchase_order purchase_order_item item_code warehouse stock_uom stock_qty base_rate conversion_factor base_net_amount",
    "fact_inventory_snapshots": "name item_code warehouse stock_uom actual_qty reserved_stock projected_qty valuation_rate stock_value",
    "fact_stock_entries": "name stock_entry_type posting_date",
    "fact_stock_ledger_entries": "name voucher_type voucher_no item_code warehouse actual_qty stock_uom stock_value_difference posting_date",
    "fact_gl_entries": "name voucher_type voucher_no posting_date account debit credit",
}
SUBMITTED = {
    "fact_purchase_orders", "fact_purchase_order_items", "fact_purchase_receipts",
    "fact_purchase_receipt_items", "fact_stock_entries",
}
LEDGERS = {"fact_stock_ledger_entries", "fact_gl_entries"}


def filter_options(path, company=None, snapshot_id=None):
    with connect(path) as db:
        db.begin()
        snapshots = db.execute("SELECT snapshot_id, company FROM etl_runs ORDER BY snapshot_id DESC").fetchall()
        selected = next((sid for sid, name in snapshots if (company is None or name == company)
                         and (snapshot_id is None or sid == snapshot_id)), None)
        if selected is None:
            raise SnapshotUnavailable("snapshot_not_found")
        options = {}
        for key, table, value, label in (
            ("suppliers", "dim_supplier", "name", "supplier_name"),
            ("items", "dim_item", "item_code", "item_name"),
            ("warehouses", "dim_warehouse", "name", "warehouse_name"),
        ):
            condition = " AND is_group = 0" if key == "warehouses" else ""
            rows = db.execute(f"SELECT {value}, {label} FROM {table} WHERE snapshot_id = ?{condition} ORDER BY {value}",
                              [selected]).fetchall()
            options[key] = [{"value": value, "label": label or value} for value, label in rows]
        return options | {"companies": sorted({name for _, name in snapshots}),
                          "snapshots": [{"id": sid, "company": name} for sid, name in snapshots],
                          "snapshot_id": selected}


class SnapshotUnavailable(Exception):
    """The requested published analytics data could not be read."""


@contextmanager
def connect(path):
    try:
        import duckdb
    except ImportError:
        raise SnapshotUnavailable("duckdb_dependency_missing") from None
    if not path.is_file():
        raise SnapshotUnavailable("snapshot_unavailable")
    try:
        with duckdb.connect(str(path), read_only=True) as db:
            yield db
    except duckdb.Error:
        raise SnapshotUnavailable("snapshot_read_failed") from None


def read_snapshot(path: Path = OUTPUT, *, company=None, snapshot_id=None):
    with connect(path) as db:
        db.begin()
        conditions, params = [], []
        if company is not None:
            conditions.append("company = ?")
            params.append(company)
        if snapshot_id is not None:
            conditions.append("snapshot_id = ?")
            params.append(snapshot_id)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        snapshot = db.execute(
            "SELECT snapshot_id, company, epoch_us(extracted_at), content_sha256, source_site "
            f"FROM etl_runs{where} ORDER BY snapshot_id DESC LIMIT 1", params,
        ).fetchone()
        if snapshot is None:
            raise SnapshotUnavailable("snapshot_not_found")
        sid, company_name, extracted_us, digest, site = snapshot
        latest_id = db.execute(
            "SELECT max(snapshot_id) FROM etl_runs WHERE company = ? AND source_site = ?",
            [company_name, site],
        ).fetchone()[0]
        data = {}
        for table, fields in TABLE_FIELDS.items():
            columns = fields.split()
            scope = " AND name = ?" if table == "dim_company" else ""
            bind = [sid, company_name] if scope else [sid]
            if table in SUBMITTED:
                scope += " AND docstatus = 1"
            if table in LEDGERS:
                scope += " AND is_cancelled = 0"
            rows = db.execute(
                f"SELECT {', '.join(columns)} FROM {table} WHERE snapshot_id = ?{scope}", bind,
            ).fetchall()
            data[table] = [dict(zip(columns, row, strict=True)) for row in rows]
        if len(data["dim_company"]) != 1 or not data["dim_company"][0]["default_currency"]:
            raise SnapshotUnavailable("snapshot_company_invalid")
        seconds, microseconds = divmod(extracted_us, 1_000_000)
        return {
            "snapshot_id": sid, "company": company_name, "source_site": site,
            "extracted_at": datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=microseconds),
            "content_sha256": digest, "is_latest": sid == latest_id,
            "currency": data["dim_company"][0]["default_currency"],
        }, data
