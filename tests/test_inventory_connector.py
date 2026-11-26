import json
import sqlite3
from unittest.mock import Mock

import pytest
import requests
from fastapi.testclient import TestClient

from sc_platform.inventory.config import IntegrationError
from sc_platform.inventory.frappe import FrappeClient
from sc_platform.inventory.storage import SnapshotStore
from sc_platform.inventory.sync import synchronize
from sc_platform.mvp.api import create_app

SITE = "http://127.0.0.1:8080"
COMPANY = "Linvanta Test Company"


def response(data, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps({"data": data}).encode()
    return result


def upstream(*, empty=False):
    warehouse = dict(name="Main - LTC", warehouse_name="Main", company=COMPANY,
                     is_group=0, disabled=0, is_rejected_warehouse=0)
    docs = {
        ("Company", COMPANY): {"name": COMPANY, "default_currency": "USD"},
        ("Item", "Part-1"): {
            "name": "Part-1", "item_code": "Part-1", "item_name": "Part",
            "item_group": "Components", "stock_uom": "Kg", "disabled": 0,
            "is_stock_item": 1, "restrict_to_companies": 0, "safety_stock": "2.125",
            "reorder_levels": [{
                "name": "policy-1", "warehouse": warehouse["name"],
                "warehouse_reorder_level": "4.125", "warehouse_reorder_qty": "10.25",
                "material_request_type": "Purchase",
            }, {
                "name": "policy-2", "warehouse": "Overflow - LTC",
                "warehouse_group": "All Warehouses - LTC", "warehouse_reorder_level": "12.5",
                "material_request_type": "Material Transfer",
            }],
        },
    }
    lists = {
        "Item Group": [{"name": "Components", "item_group_name": "Components"}],
        "Warehouse": [
            warehouse, dict(warehouse, name="Overflow - LTC", warehouse_name="Overflow"),
            dict(warehouse, name="All Warehouses - LTC", warehouse_name="All Warehouses", is_group=1),
        ],
        "Item": [] if empty else [{"name": "Part-1"}],
        "Bin": [] if empty else [
            dict(name="bin-1", item_code="Part-1", warehouse=warehouse["name"],
                 company=COMPANY, stock_uom="Kg", actual_qty=-1.125, projected_qty="2.250",
                 reserved_stock="0.250", reserved_qty="0.375", valuation_rate="1.01234567890123456789"),
            dict(name="bin-2", item_code="Part-1", warehouse="Overflow - LTC",
                 company=COMPANY, stock_uom="Kg", actual_qty=0),
        ],
    }

    def get(url, *, params, headers, timeout, allow_redirects):
        from urllib.parse import unquote

        assert timeout > 0 and not allow_redirects
        assert headers["Authorization"] == "token test_key:test_secret"
        key = tuple(map(unquote, url.split("/api/resource/")[1].split("/")))
        if params is None:
            return response(docs[key])
        if key[0] in {"Warehouse", "Bin"}:
            assert json.loads(params["filters"]) == {"company": COMPANY}
        start = params["limit_start"]
        return response(lists[key[0]][start:start + params["limit_page_length"]])

    session = Mock(spec=requests.Session)
    session.get.side_effect = get
    return FrappeClient(SITE, "test_key", "test_secret", session=session, page_size=1)


@pytest.fixture
def configured(tmp_path, monkeypatch):
    path = tmp_path / "integration.sqlite3"
    monkeypatch.setenv("LINVANTA_ERP_INVENTORY_DB", str(path))
    monkeypatch.setenv("LINVANTA_INVENTORY_SOURCE", "erpnext")
    monkeypatch.setenv("LINVANTA_ERPNEXT_COMPANY", COMPANY)
    monkeypatch.setenv("ERPNEXT_BASE_URL", SITE)
    return path


def test_sync_pagination_and_decimal_persistence(configured, tmp_path):
    client = upstream()
    snapshot = synchronize(SnapshotStore(configured), client, COMPANY)
    bin_offsets = [call.kwargs["params"]["limit_start"] for call in client.session.get.call_args_list
                   if call.args[0].endswith("/Bin")]
    assert bin_offsets == [0, 1, 2]
    # A new application reads the committed snapshot from a separate file.
    with TestClient(create_app(tmp_path / "demo.sqlite3")) as api:
        result = api.get("/api/inventory/balances", params={"limit": 1}).json()
        assert result["snapshot_id"] == snapshot and result["synchronized_at"]
        assert result["company"] == COMPANY and result["currency"] == "USD"
        assert result["source"] == "erpnext" and result["total"] == 2
        status = api.get("/api/integrations/erpnext/inventory/status").json()
        for key in ("source", "company", "currency", "snapshot_id", "synchronized_at", "stale"):
            assert status[key] == result[key]
        assert status["state"] == "success" and status["stale"] is False
        row = result["items"][0]
        assert row["item"]["product"] == "Part" and row["warehouse_id"] == "Main - LTC"
        assert row["actual_qty"] == "-1.125"
        assert row["unreserved_on_hand_qty"] == "-1.375"
        assert row["reserved_qty"] == "0.375" and row["reserved_stock"] == "0.250"
        assert row["projected_qty"] == "2.250"
        assert row["valuation_rate"] == "1.01234567890123456789"
        assert row["stock_value"] is None
        other = api.get("/api/inventory/balances", params={"offset": 1, "limit": 1}).json()["items"][0]
        assert other["actual_qty"] == "0"
        assert other["reserved_stock"] is None and other["unreserved_on_hand_qty"] is None
        policy = api.get("/api/inventory/reorder-policies", params={"warehouse": "Main - LTC"}).json()["items"][0]
        assert policy["reorder_point"] == "4.125" and policy["warehouse_group_id"] is None
        assert policy["safety_stock"] == "2.125" and policy["safety_stock_scope"] == "item"
        group_policy = api.get("/api/inventory/reorder-policies", params={"warehouse": "Overflow - LTC"}).json()["items"][0]
        assert group_policy["warehouse_group_id"] == "All Warehouses - LTC"
        assert group_policy["reorder_point"] == "12.5" and group_policy["reorder_qty"] is None
        assert api.get("/api/inventory/balances", params={"company": "Other"}).status_code == 404


@pytest.mark.parametrize(("status", "category"), [(401, "authentication"), (403, "permission")])
def test_failed_sync_keeps_prior_snapshot(configured, tmp_path, status, category):
    store = SnapshotStore(configured)
    snapshot = synchronize(store, upstream(), COMPANY)
    client = upstream()
    client.session.get.side_effect = None
    client.session.get.return_value = response("upstream private payload", status)
    with pytest.raises(IntegrationError, match=f"^{category}$"):
        synchronize(store, client, COMPANY)
    with TestClient(create_app(tmp_path / "demo.sqlite3")) as api:
        result = api.get("/api/inventory/balances").json()
        assert result["snapshot_id"] == snapshot and result["stale"]
        status = api.get("/api/integrations/erpnext/inventory/status").json()
        assert status["state"] == "failed" and status["last_attempt"]["error"] == category
        assert status["stale"] and status["snapshot_id"] == snapshot
        assert status["synchronized_at"] == result["synchronized_at"]
        assert "upstream private payload" not in json.dumps(status)


def test_interrupted_publish_is_atomic(configured, monkeypatch):
    import sc_platform.inventory.storage as storage

    store = SnapshotStore(configured)
    snapshot = synchronize(store, upstream(), COMPANY)
    original = storage.timestamp
    calls = 0

    def interrupted_timestamp():
        nonlocal calls
        calls += 1
        if calls == 2:
            raise KeyboardInterrupt
        return original()

    monkeypatch.setattr(storage, "timestamp", interrupted_timestamp)
    with pytest.raises(KeyboardInterrupt):
        synchronize(store, upstream(), COMPANY)
    latest, last_success = store.status(SITE, COMPANY)
    assert latest["state"] == "failed" and latest["error"] == "interrupted"
    assert last_success["id"] == snapshot
    with sqlite3.connect(configured) as db:
        for table in ("items", "warehouses", "balances", "reorder_policies"):
            assert db.execute(f"SELECT count(*) FROM {table} WHERE snapshot_id=?", (latest["id"],)).fetchone() == (0,)


def test_empty_success_and_demo_are_separate(configured, tmp_path, monkeypatch):
    with TestClient(create_app(tmp_path / "demo.sqlite3")) as api:
        missing = api.get("/api/inventory/balances")
        assert missing.status_code == 503 and missing.json()["detail"]["code"] == "snapshot_unavailable"
        missing_status = api.get("/api/integrations/erpnext/inventory/status").json()
        assert missing_status["state"] == "never_synced"
        assert missing_status["company"] == COMPANY and missing_status["snapshot_id"] is None
        assert not configured.exists()
        snapshot = synchronize(SnapshotStore(configured), upstream(empty=True), COMPANY)
        empty = api.get("/api/inventory/balances").json()
        assert empty["source"] == "erpnext" and empty["snapshot_id"] == snapshot
        assert empty["total"] == 0 and empty["items"] == []
        policies = api.get("/api/inventory/reorder-policies").json()
        assert policies["snapshot_id"] == snapshot and policies["items"] == []
        assert api.get("/api/integrations/erpnext/inventory/status").json()["state"] == "success"
        assert api.get("/api/overview").json()["metrics"]["inventory_units"] == 1177
        monkeypatch.setenv("LINVANTA_INVENTORY_SOURCE", "demo")
        demo = api.get("/api/inventory/balances").json()
        assert demo["source"] == "demo" and demo["total"] == 14
        assert demo["items"][0]["actual_qty"] is None
        assert demo["items"][0]["available_qty"] == "95"
        policy = api.get("/api/inventory/reorder-policies").json()
        assert policy["snapshot_id"] == demo["snapshot_id"]
        assert policy["items"][0]["safety_stock_scope"] == "warehouse"
        operational = api.get("/api/erpnext/inventory/balances").json()
        assert operational["source"] == operational["lineage"]["domain"] == "erpnext"
        assert operational["total"] == 0
        matched = api.get("/api/erpnext/inventory/reorder-policies", params={"snapshot_id": snapshot}).json()
        assert matched["lineage"]["snapshot_id"] == operational["lineage"]["snapshot_id"]
        assert api.get("/api/erpnext/inventory/balances", params={"snapshot_id": 999}).status_code == 503


def test_demo_database_cannot_be_used_for_sync(configured, tmp_path, monkeypatch):
    demo = tmp_path / "demo.sqlite3"
    monkeypatch.setenv("LINVANTA_ERP_INVENTORY_DB", str(demo))
    with TestClient(create_app(demo)) as api:
        assert api.get("/api/inventory/balances").json()["detail"]["code"] == "storage_configuration"
        with pytest.raises(IntegrationError, match="storage_configuration"):
            synchronize(SnapshotStore(demo), upstream(), COMPANY)
        assert api.get("/api/overview").json()["metrics"]["inventory_units"] == 1177
