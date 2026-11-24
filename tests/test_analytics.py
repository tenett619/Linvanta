from datetime import date, timedelta

import pandas as pd

from sc_platform.analytics import build_supplier_summary, dashboard_metrics, prepare_orders


def sample_data():
    suppliers = pd.DataFrame([
        {"supplier_id": "S1", "supplier_name": "Supplier One", "country": "China", "supplier_group": "A", "disabled": False},
        {"supplier_id": "S2", "supplier_name": "Supplier Two", "country": "Germany", "supplier_group": "B", "disabled": False},
    ])
    today = date.today()
    orders = pd.DataFrame([
        {"order_id": "PO1", "supplier_id": "S1", "supplier_name": "Supplier One", "order_date": today.isoformat(), "due_date": (today - timedelta(days=2)).isoformat(), "status": "To Receive and Bill", "grand_total": 1000, "received_pct": 0, "docstatus": 1},
        {"order_id": "PO2", "supplier_id": "S2", "supplier_name": "Supplier Two", "order_date": today.isoformat(), "due_date": (today + timedelta(days=5)).isoformat(), "status": "To Receive and Bill", "grand_total": 500, "received_pct": 50, "docstatus": 1},
    ])
    return suppliers, orders


def test_overdue_order_detection():
    suppliers, orders = sample_data()
    prepared = prepare_orders(orders)
    assert int(prepared["is_overdue"].sum()) == 1


def test_dashboard_metrics():
    suppliers, orders = sample_data()
    metrics = dashboard_metrics(orders)
    assert metrics["purchase_orders"] == 2
    assert metrics["open_orders"] == 2
    assert metrics["overdue_orders"] == 1
    assert metrics["total_order_value"] == 1500


def test_supplier_overdue_rate():
    suppliers, orders = sample_data()
    summary = build_supplier_summary(suppliers, orders).set_index("supplier_id")
    assert summary.loc["S1", "overdue_rate"] == 100
    assert summary.loc["S2", "overdue_rate"] == 0
