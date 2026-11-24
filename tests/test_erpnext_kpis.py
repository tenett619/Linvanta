from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sc_platform.erpnext_kpis.data import TABLE_FIELDS, read_snapshot
from sc_platform.erpnext_kpis.definitions import DEFINITIONS
from sc_platform.erpnext_kpis.engine import calculate
from sc_platform.erpnext_kpis.routes import kpi_router
from sc_platform.erpnext_kpis.rules import Filters

duckdb = pytest.importorskip("duckdb")


def day(value):
    return date(2026, 1, value)


SNAPSHOT = {"snapshot_id": 1, "company": "A", "currency": "USD",
            "extracted_at": datetime(2026, 1, 20, tzinfo=timezone.utc)}


def fixture():
    data = {table: [] for table in TABLE_FIELDS}
    data["dim_company"] = [{"default_inventory_account": "stock", "stock_received_but_not_billed": "accrual"}]
    data["dim_supplier"] = [{"name": "S", "supplier_name": "Supplier"}]
    data["fact_purchase_orders"] = [
        dict(name="P1", supplier="S", status="To Receive", transaction_date=day(1), schedule_date=day(10), base_grand_total=D(150)),
        dict(name="P2", supplier="S", status="To Receive", transaction_date=day(2), schedule_date=day(11), base_grand_total=D(50)),
    ]
    for key, parent, item, qty, price in (("L1", "P1", "X", 10, 10), ("L2", "P1", "Y", 5, 10),
                                         ("L3", "P2", "X", 5, 10)):
        data["fact_purchase_order_items"].append(dict(
            name=key, parent=parent, item_code=item, warehouse="W", schedule_date=None,
            stock_qty=D(qty), base_net_amount=D(qty * price), base_rate=D(price), conversion_factor=D(1),
        ))
    for key, posting, po, child, item, qty, rate in (
        ("R1", 8, "P1", "L1", "X", 4, 11), ("R2", 12, "P1", "L1", "X", 6, 10),
        ("R3", 8, "P1", "L2", "Y", 5, 10), ("R4", 9, "P2", "L3", "X", 2, 10),
    ):
        data["fact_purchase_receipts"].append(dict(name=key, supplier="S", posting_date=day(posting),
                                                   base_grand_total=D(qty * rate)))
        data["fact_purchase_receipt_items"].append(dict(name=key + "L", parent=key, purchase_order=po,
            purchase_order_item=child, item_code=item, warehouse="W", stock_qty=D(qty), base_rate=D(rate),
            base_net_amount=D(qty * rate), conversion_factor=D(1)))
    data["fact_inventory_snapshots"] = [
        dict(item_code="X", warehouse="W", actual_qty=D(0), projected_qty=D(2), stock_value=D(0), stock_uom="Kg"),
        dict(item_code="Y", warehouse="W", actual_qty=D(4), projected_qty=D(4), stock_value=D(40), stock_uom="Nos"),
    ]
    data["fact_stock_entries"] = [dict(name="T", stock_entry_type="Material Transfer")]
    for wh, qty in (("W", -2), ("Z", 2)):
        data["fact_stock_ledger_entries"].append(dict(voucher_type="Stock Entry", voucher_no="T", item_code="Y",
            warehouse=wh, stock_uom="Nos", actual_qty=D(qty), stock_value_difference=D(qty * 10), posting_date=day(8)))
    for account, debit, credit in (("stock", 44, 0), ("accrual", 0, 44)):
        data["fact_gl_entries"].append(dict(voucher_type="Purchase Receipt", voucher_no="R1", posting_date=day(8),
                                           account=account, debit=D(debit), credit=D(credit)))
    return data


def metrics(data=None, **filters):
    return calculate(fixture() if data is None else data, SNAPSHOT, Filters(**filters))["categories"]


def test_formulas_grains_and_split_receipts():
    m = metrics()
    p = m["procurement"]
    assert (p["purchase_order_count"], p["total_purchase_spend"], p["average_purchase_order_value"]) == (2, 200, 100)
    assert p["outstanding_purchase_order_value"] == 30
    assert p["purchase_order_fulfillment_rate"] == D("0.8")
    assert p["purchase_price_variance"] == {"value": 4, "eligible_lines": 4, "excluded_lines": 0}
    assert (p["purchase_receipt_count"], p["purchase_receipt_value"]) == (4, 174)
    assert m["fulfillment"]["receipt_completion_rate"] == D("0.5")
    assert m["fulfillment"]["overdue_purchase_orders"] == m["fulfillment"]["partially_received_orders"] == 1
    supplier, = m["supplier"]
    performance = supplier["supplier_delivery_performance"]
    assert supplier["supplier_on_time_delivery_rate"] == D("0.5")
    assert performance["first_delivery_on_time_rate"] == 1
    assert supplier["average_supplier_lead_time"] == 9
    assert performance["orders"][0] == {"purchase_order": "P1", "first_delivery_date": day(8), "completion_date": day(12)}
    assert performance["lines_completed_after_first_delivery"] == 1
    assert performance["matured_lines"] == 3 and performance["on_time_matured_lines"] == 1


def test_date_cohort_and_posting_windows():
    m = metrics(date_from=day(2), date_to=day(10))
    assert m["procurement"]["purchase_order_count"] == 1
    assert m["procurement"]["purchase_receipt_count"] == 3
    assert m["fulfillment"]["overdue_purchase_orders"] == 0
    assert m["inventory"]["total_inventory_value"] == 40
    m = metrics(date_to=day(10))
    assert m["fulfillment"]["fully_received_orders"] == 0
    assert m["supplier"][0]["supplier_delivery_performance"]["orders"][0]["completion_date"] is None


def test_item_and_warehouse_filters_do_not_duplicate_header_or_gl():
    m = metrics(item="X", warehouse="W")
    assert m["procurement"]["total_purchase_spend"] == 150
    assert m["procurement"]["purchase_order_count"] == 2
    assert m["inventory"]["position_count"] == 1
    assert m["financial"]["gl_debit_credit_reconciliation"]["debit"] == 44
    assert m["financial"]["gl_debit_credit_reconciliation"]["credit"] == 44
    assert m["financial"]["stock_in_hand"]["status"] == "unavailable"
    assert metrics(supplier="S")["inventory"]["status"] == "unavailable"


def test_returns_reopen_and_redelivery_resets_completion():
    data = fixture()
    for key, posting, qty in (("RET", 13, -2), ("NEW", 16, 2)):
        data["fact_purchase_receipts"].append(dict(name=key, supplier="S", posting_date=day(posting), base_grand_total=D(qty * 10)))
        data["fact_purchase_receipt_items"].append(dict(data["fact_purchase_receipt_items"][0],
                                                      name=key+"L", parent=key, stock_qty=D(qty), base_rate=D(10)))
    assert metrics(data, date_to=day(15))["fulfillment"]["fully_received_orders"] == 0
    orders = metrics(data)["supplier"][0]["supplier_delivery_performance"]["orders"]
    assert orders[0]["completion_date"] == day(16)


def test_missing_values_and_empty_denominators():
    data = fixture()
    data["fact_purchase_order_items"][0]["stock_qty"] = None
    data["fact_purchase_orders"][0]["base_grand_total"] = None
    data["fact_inventory_snapshots"][0]["stock_value"] = None
    m = metrics(data)
    assert m["procurement"]["total_purchase_spend"] is None
    assert m["fulfillment"]["unclassified_orders"] == 1
    assert m["inventory"]["total_inventory_value"] is None
    empty = metrics(item="missing")
    assert empty["procurement"]["total_purchase_spend"] == 0
    assert empty["procurement"]["average_purchase_order_value"] is None
    assert empty["fulfillment"]["receipt_completion_rate"] is None
    assert empty["warehouse"]["warehouse_concentration"] is None


def test_movement_and_finance_report_exceptions():
    m = metrics()
    assert m["inventory"]["inventory_turnover"]["status"] == "unavailable"
    assert m["inventory"]["days_of_inventory"]["value"] is None
    assert m["warehouse"]["zero_stock_positions"] == 1
    transfer, = m["warehouse"]["stock_movement_summary"]["by_movement_type"]
    assert (transfer["voucher_count"], transfer["ledger_rows"], transfer["stock_value_change"]) == (1, 2, 0)
    data = fixture()
    data["fact_gl_entries"][1]["credit"] = D(40)
    f = metrics(data)["financial"]
    assert f["gl_debit_credit_reconciliation"]["unbalanced_vouchers"] == 1
    assert f["voucher_level_accounting_balance"][0]["difference"] == 4


def test_definitions_are_complete():
    assert len(DEFINITIONS) == 35
    for definition in DEFINITIONS.values():
        assert len(definition) == 10 and all(definition.values())


def test_missing_snapshot_and_bad_filters(tmp_path):
    app = FastAPI()
    app.include_router(kpi_router(tmp_path / "missing.duckdb"))
    with TestClient(app) as client:
        assert client.get("/api/erpnext/kpis").status_code == 503
        assert client.get("/api/erpnext/kpis?date_from=2026-01-02&date_to=2026-01-01").status_code == 422
        assert client.get("/api/erpnext/kpis/definitions").json()["definitions"] == DEFINITIONS


def test_company_snapshot_and_currency_isolation(tmp_path):
    from sc_platform.erpnext_analytics.load import publish
    from sc_platform.erpnext_analytics.transform import transform
    from test_erpnext_analytics import COMPANY, source

    path = tmp_path / "kpis.duckdb"
    extracted_at = datetime(2026, 11, 14, tzinfo=timezone.utc)
    for company, currency in ((COMPANY, "USD"), ("Other", "BRL")):
        docs = deepcopy(source())
        for rows in docs.values():
            for row in rows:
                if "company" in row:
                    row["company"] = company
        docs["Company"][0].update(name=company, default_currency=currency)
        tables, counts, checks = transform(docs, company)
        publish(path, site="https://erp.example", company=company, started=extracted_at,
                finished=extracted_at, tables=tables, counts=counts, checks=checks)
    app = FastAPI()
    app.include_router(kpi_router(path))
    with TestClient(app) as client:
        r = client.get("/api/erpnext/kpis", params={"company": COMPANY})
        assert r.status_code == 200
        body = r.json()
        assert body["snapshot"]["currency"] == "USD"
        assert body["categories"]["procurement"]["total_purchase_spend"] == "123456789.123456789"
        assert client.get("/api/erpnext/kpis", params={"company": "Other"}).json()["snapshot"]["currency"] == "BRL"
        assert client.get("/api/erpnext/kpis", params={"company": "Other", "snapshot_id": 1}).status_code == 404


def test_lab_snapshot_baselines():
    from sc_platform.erpnext_analytics.load import OUTPUT

    if not OUTPUT.is_file():
        pytest.skip("Local lab snapshot is not installed")
    snapshot, data = read_snapshot(OUTPUT, company="Linvanta Test Company", snapshot_id=1)
    m = calculate(data, snapshot, Filters())["categories"]
    p = m["procurement"]
    assert (p["purchase_order_count"], p["total_purchase_spend"]) == (30, D("43987.02"))
    assert (p["purchase_receipt_count"], p["purchase_receipt_value"]) == (24, D("26886.10"))
    assert m["warehouse"]["stock_movement_summary"]["ledger_rows"] == 33
    assert (m["inventory"]["position_count"], m["inventory"]["total_inventory_value"]) == (18, D("21077.10"))
    f = m["financial"]
    assert f["inventory_to_stock_in_hand_difference"] == 0
    gl = f["gl_debit_credit_reconciliation"]
    assert (gl["ledger_rows"], gl["debit"], gl["credit"], gl["voucher_count"]) == (54, D("32695.10"), D("32695.10"), 27)


def test_dashboard_details_use_same_scope_as_kpis():
    from sc_platform.erpnext_analytics.load import OUTPUT

    if not OUTPUT.is_file():
        pytest.skip("Local lab snapshot is not installed")
    app = FastAPI()
    app.include_router(kpi_router(OUTPUT))
    with TestClient(app) as client:
        options = client.get("/api/erpnext/kpis/filter-options", params={"snapshot_id": 1}).json()
        assert options["snapshot_id"] == 1
        assert "Linvanta Test Company" in options["companies"]
        assert "LNV-TEST-SKU-PANEL" in {item["value"] for item in options["items"]}
        assert client.get("/api/erpnext/kpis/filter-options", params={"snapshot_id": 999999}).status_code == 404
        base = {"snapshot_id": 1}
        original = client.get("/api/erpnext/kpis", params=base).json()
        body = client.get("/api/erpnext/kpis", params=base | {"dashboard": True}).json()
        assert body["categories"] == original["categories"]
        assert "dashboard" not in original
        lineage = body["lineage"]
        assert lineage["domain"] == "erpnext"
        assert lineage["classification"] == "SYNTHETIC"
        assert lineage["snapshot_id"] == body["snapshot"]["snapshot_id"]
        assert lineage["record_count"] == 30 and lineage["coverage_start"] == "2026-09-14"
        assert {check["status"] for check in body["data_quality"]["availability"]} == {"unavailable"}
        assert "demand_history" not in body
        details = body["dashboard"]
        assert len({row["id"] for row in details["purchase_orders"]}) == 30
        assert len(details["receipt_lines"]) == 24
        assert len(details["gl"]) == body["categories"]["financial"]["gl_debit_credit_reconciliation"]["ledger_rows"] == 54
        assert sum(D(row["value"]) for row in details["spend_by_item"]) == D("43987.02")
        assert len(details["overall_delivery"]) == 1
        scoped = client.get("/api/erpnext/kpis", params=base | {"dashboard": True, "item": "LNV-TEST-SKU-PANEL",
                            "warehouse": "Finished Goods - LTC"}).json()
        row, = scoped["dashboard"]["inventory"]
        assert D(row["actual_qty"]) == D(row["stock_value"]) == 0
        assert all(line["item"] == row["item_code"] for line in scoped["dashboard"]["purchase_orders"])
