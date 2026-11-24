import sqlite3

from fastapi.testclient import TestClient

from sc_platform.mvp.api import create_app


def test_dashboard_and_repeatable_database(tmp_path):
    path = tmp_path / "demo.sqlite3"
    for _ in range(2):
        with TestClient(create_app(path)) as client:
            response = client.get("/api/overview")
            assert response.status_code == 200
            data = response.json()
            assert client.get("/api/demo/overview").json() == data
            assert data["lineage"]["domain"] == "demo"
            assert data["lineage"]["classification"] == "SYNTHETIC"
            assert data["lineage"]["coverage_start"] == "2026-10-02"
            assert data["metrics"] == {
                "suppliers": 3, "open_orders": 3, "inventory_units": 295,
                "in_transit": 2, "delayed_shipments": 1, "risks": 3,
            }
            assert data["suppliers"][0]["received_count"] == 1
            assert data["suppliers"][0]["on_time_count"] == 0
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        records = connection.execute(
            "SELECT sku, date(?, day || ' days'), units FROM demand_history ORDER BY sku, day",
            (data["date"],),
        ).fetchall()
        assert len(records) == 90
        assert data["demand_history"] == [
            {"sku": sku, "date": date, "units": units} for sku, date, units in records
        ]


def test_scenarios_compare_against_same_baseline(tmp_path):
    with TestClient(create_app(tmp_path / "demo.sqlite3")) as client:
        for event, target in [("supplier_delay", 1), ("shipment_delay", 1001), ("demand_increase", None)]:
            response = client.post("/api/scenario", json={
                "sku": "MTR-01", "event": event, "magnitude": 30, "target_id": target,
            })
            assert response.status_code == 200
            data = response.json()
            assert data["lineage"]["domain"] == "demo"
            assert data["baseline"]["unfulfilled"] == 0
            assert data["disrupted"]["unfulfilled"] > 0
            assert data["extra_cost"] == data["disrupted"]["unfulfilled"] * 30


def test_invalid_scenarios(tmp_path):
    with TestClient(create_app(tmp_path / "demo.sqlite3")) as client:
        for magnitude, target in [(0, 1), (7, 99), (7, None)]:
            response = client.post("/api/scenario", json={
                "sku": "MTR-01", "event": "supplier_delay", "magnitude": magnitude, "target_id": target,
            })
            assert response.status_code == 422
