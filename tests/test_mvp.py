import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
from itertools import combinations
from statistics import correlation, mean

import pytest
from sqlalchemy.orm import Session

from fastapi.testclient import TestClient

from sc_platform.mvp.api import create_app
from sc_platform.mvp import database
from sc_platform.mvp.demo_fixtures import demand_history, v2_demand_history
from sc_platform.mvp.repository import load_snapshot
from sc_platform.mvp.service import overview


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
            assert data["lineage"]["coverage_start"] == "2026-07-12"
            assert data["lineage"]["coverage_end"] == "2026-10-31"
            assert data["metrics"] == {
                "suppliers": 5, "open_orders": 8, "inventory_units": 1177,
                "in_transit": 6, "delayed_shipments": 1, "risks": 5,
            }
            assert data["suppliers"][0]["received_count"] == 2
            assert data["suppliers"][0]["on_time_count"] == 0
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        records = connection.execute(
            "SELECT sku, date(?, day || ' days'), units FROM demand_history ORDER BY sku, day",
            (data["date"],),
        ).fetchall()
        assert len(records) == 784
        assert connection.execute("PRAGMA user_version").fetchone() == (3,)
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
            assert data["extra_cost"] == data["disrupted"]["unfulfilled"] * 29.5


def test_invalid_scenarios(tmp_path):
    with TestClient(create_app(tmp_path / "demo.sqlite3")) as client:
        for magnitude, target in [(0, 1), (7, 99), (7, None)]:
            response = client.post("/api/scenario", json={
                "sku": "MTR-01", "event": "supplier_delay", "magnitude": magnitude, "target_id": target,
            })
            assert response.status_code == 422


def test_demand_profiles_are_repeatable_distinct_and_not_periodic():
    rows = list(demand_history())
    assert rows == list(demand_history())
    profiles = defaultdict(dict)
    for sku, day, units in rows:
        assert units >= 0 and day not in profiles[sku]
        profiles[sku][day] = units
    assert len(profiles) == 7
    anchor = date(2026, 11, 1)
    weekend_ratios = {}
    for sku, profile in profiles.items():
        assert sorted(profile) == list(range(-112, 0))
        values = list(profile.values())
        assert all(type(value) is int and value >= 0 for value in values)
        assert sum(a != b for a, b in zip(values, values[7:])) > len(values) // 2
        groups = defaultdict(list)
        for day, qty in profile.items():
            groups[(anchor + timedelta(days=day)).weekday() >= 5].append(qty)
        weekend_ratios[sku] = mean(groups[True]) / mean(groups[False])
    assert weekend_ratios["CPL-06"] < .15
    assert .55 < weekend_ratios["PCB-02"] < .80
    assert weekend_ratios["BRG-03"] > .85
    assert weekend_ratios["CON-05"] > 1

    old = defaultdict(list)
    for sku, _, units in v2_demand_history():
        old[sku].append(units)

    def average_pairwise_correlation(series):
        return mean(correlation(a, b) for a, b in combinations(series, 2))

    assert average_pairwise_correlation([list(p.values()) for p in profiles.values()]) < (
        average_pairwise_correlation(old.values()) / 2
    )


def test_operational_statuses_and_warnings_reconcile(tmp_path):
    engine = database.open_database(tmp_path / "demo.sqlite3")
    try:
        database.migrate(engine)
        with Session(engine) as session:
            rows = load_snapshot(session)
            orders = {o.id: o for o in rows["purchase_orders"]}
            shipments = {s.order_id: s for s in rows["shipments"]}
            assert len(rows["inventory"]) == 14
            assert len({r.warehouse for r in rows["inventory"]}) == 3
            assert all(0 <= r.safety_stock <= r.reorder_level and r.available >= 0 for r in rows["inventory"])
            assert all(o.received_day <= 0 and -4 <= o.received_day - o.due_day <= 4
                       for o in orders.values() if o.received_day is not None)
            assert all(orders[i].received_day is None and s.expected_day >= 0 for i, s in shipments.items())
            result = overview(rows)
            assert Counter(o["status"] for o in result["purchases"]) == {"已收货": 8, "待收货": 7, "逾期": 1}
            delayed = [o for o in result["purchases"] if o["eta_exceptions"]]
            assert [o["id"] for o in delayed] == [1002]
            assert result["metrics"]["delayed_shipments"] == len(delayed)
            assert result["metrics"]["open_orders"] == sum(o.received_day is None for o in orders.values())
            assert result["metrics"]["in_transit"] == len(shipments)
            assert result["metrics"]["inventory_units"] == sum(r.available for r in rows["inventory"])
            assert sum("1002" in risk for risk in result["risks"]) == 1
            assert result["metrics"]["risks"] == len(result["risks"])
            # A late ETA before the PO is overdue must still be in the queue.
            shipments[1001].expected_day = 5
            more = overview(rows)
            assert more["metrics"]["delayed_shipments"] == 2
            assert more["metrics"]["risks"] == result["metrics"]["risks"] + 1
            # A received order must not count as in transit, even if a shipment row remains.
            orders[1001].received_day = 0
            received = next(o for o in overview(rows)["purchases"] if o["id"] == 1001)
            assert (received["status"], received["eta"], received["eta_exceptions"]) == ("已收货", None, [])
    finally:
        engine.dispose()


def make_v2_database(path):
    engine = database.open_database(path)
    database.migrate(engine)
    engine.dispose()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA user_version = 2")
        db.execute("DELETE FROM demand_history")
        db.executemany("INSERT INTO demand_history (sku, day, units) VALUES (?, ?, ?)", v2_demand_history())
        db.execute("UPDATE inventory SET available = 12 WHERE id = 1")


def test_v2_refresh_backs_up_and_only_replaces_demo_demand(tmp_path):
    path = tmp_path / "demo.sqlite3"
    make_v2_database(path)
    with TestClient(create_app(path)) as client:
        old_data = client.get("/api/demo/overview").json()
        assert old_data["demand_history"][0]["units"] == sorted(v2_demand_history())[0][2]
        assert client.post("/api/procurement/rfq/records/demo").status_code == 201
    rfq_path = tmp_path / "rfq.sqlite3"
    rfq_before = rfq_path.read_bytes()
    assert not list(tmp_path.glob("*.backup-*"))
    backup = database.refresh_demo(path)
    assert backup and backup.name.startswith("demo.sqlite3.backup-")
    with closing(sqlite3.connect(backup)) as old:
        assert old.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert old.execute("PRAGMA user_version").fetchone() == (2,)
        assert old.execute("SELECT available FROM inventory WHERE id = 1").fetchone() == (12,)
        assert old.execute("SELECT sku, day, units FROM demand_history ORDER BY sku, day").fetchall() == sorted(v2_demand_history())
    with TestClient(create_app(path)) as client:
        new_data = client.get("/api/demo/overview").json()
    assert len(new_data["demand_history"]) == 784
    assert new_data.pop("demand_history") != old_data.pop("demand_history")
    assert new_data == old_data
    assert rfq_path.read_bytes() == rfq_before
    assert database.refresh_demo(path) is None
    assert list(tmp_path.glob("*.backup-*")) == [backup]


@pytest.mark.parametrize("edit, message", [
    ("UPDATE demand_history SET units = units + 1 WHERE sku = 'MTR-01' AND day = -1", "local changes"),
    ("DELETE FROM demand_history WHERE day = -1", "local changes"),
    ("PRAGMA user_version = 1", "Demo v1 is preserved"),
])
def test_refresh_does_not_overwrite_custom_or_legacy_data(tmp_path, edit, message):
    path = tmp_path / "demo.sqlite3"
    make_v2_database(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(edit)
    before = path.read_bytes()
    with pytest.raises(ValueError, match=message):
        database.refresh_demo(path)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob("*.backup-*"))


def test_failed_refresh_rolls_back_and_preserves_backup(tmp_path, monkeypatch):
    path = tmp_path / "demo.sqlite3"
    make_v2_database(path)

    def broken_history():
        raise RuntimeError("fixture failure")

    monkeypatch.setattr(database, "demand_history", broken_history)
    with pytest.raises(RuntimeError, match="fixture failure"):
        database.refresh_demo(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM demand_history").fetchone() == (784,)
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
    assert len(list(tmp_path.glob("*.backup-*"))) == 1


def test_refresh_rejects_non_demo_database(tmp_path):
    path = tmp_path / "other.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA user_version = 1")
        db.execute("CREATE TABLE protected (id INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO protected VALUES (17)")
    previous = path.read_bytes()
    with pytest.raises(ValueError, match="recognized Demo"):
        database.refresh_demo(path)
    assert path.read_bytes() == previous
    assert not list(tmp_path.glob("*.backup-*"))
