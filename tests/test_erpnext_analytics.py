from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

duckdb = pytest.importorskip("duckdb")

from sc_platform.erpnext_analytics.etl import rebuild
from sc_platform.erpnext_analytics.extract import ExtractionError, extract
from sc_platform.erpnext_analytics.load import publish
from sc_platform.erpnext_analytics.transform import QualityError, transform
from sc_platform.inventory.frappe import FrappeClient

COMPANY = "Test Company"
USER = "audit-reader"
NOW = "2026-11-13 10:00:00.123456"


def doc(name, **values):
    return {"name": name, "docstatus": 0, "creation": NOW, "modified": NOW, **values}


def child(name, parent, parenttype, doctype, **values):
    return doc(name, parent=parent, parenttype=parenttype, parentfield="items", doctype=doctype, idx=1, **values)


def source():
    amount = D("123456789.123456789")
    inventory = dict(company=COMPANY, item_code="SKU", stock_uom="Kg", warehouse="Stores")
    dated = dict(company=COMPANY, posting_date="2026-11-13", posting_time="10:00:0.123456")
    purchase = dict(company=COMPANY, supplier="SUP", currency="USD", conversion_rate=1, grand_total=amount,
                    base_grand_total=amount)
    item = dict(item_code="SKU", stock_uom="Kg", warehouse="Stores", uom="Kg", qty=1, stock_qty=1,
                conversion_factor=1, rate=amount, amount=amount, net_amount=amount, base_net_amount=amount)
    return {
        "Company": [doc(COMPANY, default_currency="USD")],
        "Item": [doc("SKU", item_code="SKU", stock_uom="Kg", item_group="Items")],
        "Supplier": [doc("SUP", supplier_group="Suppliers")],
        "Item Group": [doc("Items")],
        "Supplier Group": [doc("Suppliers")],
        "UOM": [doc("Kg")],
        "Warehouse": [doc("Stores", company=COMPANY)],
        "Account": [doc(name, company=COMPANY, account_currency="USD") for name in ("Stock", "Accrual")],
        "Purchase Order": [doc("PO", docstatus=1, transaction_date="2026-11-13", **purchase, items=[
            child("PO-LINE", "PO", "Purchase Order", "Purchase Order Item", docstatus=1, **item),
        ])],
        "Purchase Receipt": [doc("PR", docstatus=1, **(dated | purchase), items=[
            child("PR-LINE", "PR", "Purchase Receipt", "Purchase Receipt Item", docstatus=1, **item,
                  purchase_order="PO", purchase_order_item="PO-LINE", valuation_rate=amount),
        ])],
        "Stock Entry": [],
        "Stock Ledger Entry": [doc("SLE", **(dated | inventory), posting_datetime=NOW, actual_qty=1,
                                   qty_after_transaction=1, stock_value=amount, stock_value_difference=amount,
                                   voucher_type="Purchase Receipt", voucher_no="PR", voucher_detail_no="PR-LINE",
                                   is_cancelled=0)],
        "Bin": [doc("BIN", **inventory, actual_qty=1, projected_qty=2, reserved_stock=0,
                    stock_value=amount, valuation_rate=amount)],
        "GL Entry": [
            doc(name, company=COMPANY, posting_date="2026-11-13", account=account, account_currency="USD",
                debit=debit, credit=credit, voucher_type="Purchase Receipt", voucher_no="PR", is_cancelled=0)
            for name, account, debit, credit in [("GL-1", "Stock", amount, 0), ("GL-2", "Accrual", 0, amount)]
        ],
    }


class Response:
    def __init__(self, status, body):
        self.status_code = status
        self.body = body

    def json(self, **kwargs):
        return self.body


class Session:
    def __init__(self, docs, fail=None, duplicate=None, short_count=None, changed=None):
        self.docs = docs
        self.fail = fail
        self.duplicate = duplicate
        self.short_count = short_count
        self.changed = changed
        self.pages = []

    def get(self, url, *, params, headers, timeout, allow_redirects):
        from urllib.parse import unquote

        assert headers["Authorization"] == "token test:test"
        assert not allow_redirects
        route = url.split("/api/")[1]
        if route == "method/frappe.auth.get_logged_user":
            return Response(200, {"message": USER})
        if route == "method/frappe.client.get_count":
            dt = params["doctype"]
            return Response(200, {"message": len(self.docs[dt]) + (dt == self.short_count)})
        _, dt, *name = route.split("/")
        dt = unquote(dt)
        if self.fail and self.fail[:2] == (dt, bool(name)):
            return Response(self.fail[2], {"message": "secret upstream response"})
        rows = self.docs[dt]
        if name:
            row = next(row for row in rows if row["name"] == unquote(name[0]))
            return Response(200, {"data": dict(row, modified="changed") if dt == self.changed else row})
        offset = params["limit_start"]
        self.pages.append((dt, offset))
        if dt == self.duplicate and offset == 1:
            offset = 0
        rows = rows[offset:offset + params["limit_page_length"]]
        return Response(200, {"data": [{"name": row["name"], "modified": row["modified"]} for row in rows]})


def client(session):
    return FrappeClient("http://localhost:8080", "test", "test", session=session, page_size=1)


def test_paginated_rebuild_and_decimal_aggregation(tmp_path):
    path = tmp_path / "analytics.duckdb"
    session = Session(source())
    first = rebuild(client(session), USER, COMPANY, path)
    assert first["published"]
    assert ("GL Entry", 2) in session.pages
    second = rebuild(client(Session(source())), USER, COMPANY, path)
    assert not second["published"] and first["snapshot_id"] == second["snapshot_id"]
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM etl_runs").fetchone() == (1,)
        assert db.execute("SELECT sum(debit), sum(credit) FROM fact_gl_entries").fetchone() == (D("123456789.123456789"),) * 2
        assert db.execute("SELECT posting_time FROM fact_purchase_receipts").fetchone()[0].isoformat() == "10:00:00.123456"


@pytest.mark.parametrize(("options", "message"), [
    ({"fail": ("Supplier", True, 403)}, "Supplier document GET: HTTP 403"),
    ({"fail": ("Account", False, 403)}, "Account list/count: HTTP 403"),
    ({"fail": ("Item", False, 401)}, "Item list/count: authentication"),
    ({"duplicate": "Account"}, "invalid_page"),
    ({"short_count": "Supplier"}, "paginated names disagree"),
    ({"changed": "Item"}, "source changed during extraction"),
])
def test_extraction_failure_is_sanitized_and_never_published(tmp_path, options, message):
    path = tmp_path / "analytics.duckdb"
    with pytest.raises(ExtractionError, match=message) as exc:
        rebuild(client(Session(source(), **options)), USER, COMPANY, path)
    assert "secret" not in str(exc.value)
    assert not path.exists()


def test_rejects_wrong_identity():
    with pytest.raises(ExtractionError, match="identity"):
        extract(client(Session(source())), "other", COMPANY)


@pytest.mark.parametrize(("doctype", "field", "value", "message"), [
    ("Purchase Receipt Item", "parent", "wrong", "invalid parent"),
    ("Purchase Receipt Item", "purchase_order_item", "wrong", "missing fact_purchase_order_items"),
    ("Stock Ledger Entry", "voucher_detail_no", "wrong", "missing fact_purchase_receipt_items"),
    ("Stock Ledger Entry", "warehouse", "wrong", "missing dim_warehouse"),
    ("GL Entry", "voucher_no", "wrong", "missing fact_purchase_receipts"),
    ("GL Entry", "debit", 1, "unbalanced active voucher"),
    ("GL Entry", "account_currency", "BRL", "account currency mismatch"),
    ("Bin", "stock_value", D("0.0000000001"), "out-of-precision"),
    ("Bin", "stock_value", None, "missing required value"),
    ("Bin", "actual_qty", 2, "differs from latest ledger"),
])
def test_quality_gates(doctype, field, value, message):
    docs = source()
    row = docs["Purchase Receipt"][0]["items"][0] if doctype == "Purchase Receipt Item" else docs[doctype][0]
    row[field] = value
    with pytest.raises(QualityError, match=message):
        transform(docs, COMPANY)


def test_duplicate_child_and_mismatched_po_parent():
    docs = source()
    original = docs["Purchase Order"][0]
    second = dict(original, name="PO-2", items=[dict(original["items"][0], parent="PO-2")])
    docs["Purchase Order"].append(second)
    with pytest.raises(QualityError, match="duplicate document identifier"):
        transform(docs, COMPANY)
    second["items"][0]["name"] = "PO-LINE-2"
    docs["Purchase Receipt"][0]["items"][0]["purchase_order_item"] = "PO-LINE-2"
    with pytest.raises(QualityError, match="inconsistent PO parent"):
        transform(docs, COMPANY)


def test_draft_and_cancelled_documents_are_preserved():
    docs = source()
    original = docs["Purchase Order"][0]
    for status in (0, 2):
        name = f"PO-{status}"
        docs["Purchase Order"].append(dict(original, name=name, docstatus=status, items=[
            dict(original["items"][0], name=f"LINE-{status}", parent=name, docstatus=status),
        ]))
    tables, _, _ = transform(docs, COMPANY)
    assert {row["docstatus"] for row in tables["fact_purchase_orders"].values()} == {0, 1, 2}


def test_empty_company_and_lab_guard(tmp_path):
    docs = {key: rows if key == "Company" else [] for key, rows in source().items()}
    summary = rebuild(client(Session(docs)), USER, COMPANY, tmp_path / "empty.duckdb")
    assert summary["checks"]["inventory_positions"] == "0"
    with pytest.raises(QualityError, match="Lab reconciliation"):
        transform(docs, COMPANY, verify_lab=True)


def test_interruption_during_extraction_preserves_previous_snapshot(tmp_path):
    path = tmp_path / "analytics.duckdb"
    rebuild(client(Session(source())), USER, COMPANY, path)

    class Interrupted(Session):
        def get(self, *args, **kwargs):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        rebuild(client(Interrupted(source())), USER, COMPANY, path)
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT snapshot_id FROM latest_snapshots").fetchall() == [(1,)]


def test_transaction_rollback_and_previous_success_retention(tmp_path):
    path = tmp_path / "analytics.duckdb"
    rebuild(client(Session(source())), USER, COMPANY, path)
    docs = source()
    docs["Bin"][0]["projected_qty"] = 3
    tables, counts, checks = transform(docs, COMPANY)
    tables["fact_inventory_snapshots"]["BIN"]["projected_qty"] = "invalid"
    now = datetime.now(timezone.utc)
    with pytest.raises(duckdb.ConversionException):
        publish(path, site="http://localhost:8080", company=COMPANY, started=now, finished=now,
                tables=tables, counts=counts, checks=checks)
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT snapshot_id FROM etl_runs").fetchall() == [(1,)]
    assert rebuild(client(Session(docs)), USER, COMPANY, path)["snapshot_id"] == 2
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT snapshot_id, projected_qty FROM fact_inventory_snapshots ORDER BY snapshot_id").fetchall() == [(1, 2), (2, 3)]
        assert db.execute("SELECT snapshot_id FROM latest_snapshots").fetchall() == [(2,)]


def test_delayed_rebuild_cannot_replace_newer_extraction(tmp_path):
    from datetime import timedelta

    path = tmp_path / "analytics.duckdb"
    rebuild(client(Session(source())), USER, COMPANY, path)
    docs = source()
    docs["Bin"][0]["projected_qty"] = 3
    tables, counts, checks = transform(docs, COMPANY)
    old = datetime.now(timezone.utc) - timedelta(hours=1)
    with pytest.raises(QualityError, match="newer extraction"):
        publish(path, site="http://localhost:8080", company=COMPANY, started=old, finished=old,
                tables=tables, counts=counts, checks=checks)
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT snapshot_id FROM latest_snapshots").fetchall() == [(1,)]
