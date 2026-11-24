import csv
import hashlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

duckdb = pytest.importorskip("duckdb")

from sc_platform.olist.etl import build
from sc_platform.olist.routes import olist_router


@pytest.fixture
def dataset(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    source_schema = json.loads(
        (Path(__file__).resolve().parents[1] / "data/olist/manifest.json").read_text()
    )["schema"]
    stamp = "2020-01-01 12:00:00"
    estimate = "2020-01-03 00:00:00"
    orders = [
        ("1", "delivered", "2020-01-03 18:00:00", stamp),
        ("2", "delivered", "2020-01-05 12:00:00", stamp),
        ("3", "delivered", "", ""),
        ("4", "canceled", "2020-01-07 12:00:00", stamp),
        ("5", "delivered", "2019-12-31 10:00:00", stamp),
        ("6", "delivered", "2020-02-30 12:00:00", stamp),
    ]
    rows = {
        "customers": [("c", "repeat", "01234", "Alpha", "SP")],
        "geolocation": [("01234", "-23", "-46", "Alpha", "SP"),
                        ("01234", "-23", "-46", "Alpha", "SP"),
                        ("01234", "-25", "-48", "Beta", "SP")],
        "products": [("p", "category", "", "", "", "", "", "", "")],
        "product_category_name_translation": [("category", "translated")],
        "sellers": [("s1", "01234", "Alpha", "SP"), ("s2", "01234", "Alpha", "SP")],
        "orders": [(key, "c", status, stamp, stamp, carrier, delivery, estimate)
                   for key, status, delivery, carrier in orders],
        "order_items": [("1", 1, "p", "s1", stamp, 10, 1), ("1", 2, "p", "s1", stamp, 20, 2),
                        ("1", 3, "p", "s2", stamp, 30, 3)],
        "order_payments": [("1", 1, "card", 1, 33), ("1", 2, "voucher", 1, 33), ("2", 1, "card", 1, 20)],
        "order_reviews": [("r", "1", 5, "", "free text", stamp, stamp),
                          ("r", "2", 3, "", "", stamp, stamp)],
    }

    def write():
        files = {}
        for name, values in rows.items():
            path = raw / f"{name}.csv"
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow([column["column"] for column in source_schema[name]])
                writer.writerows(values)
            files[name] = {"filename": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                           "bytes": path.stat().st_size, "rows": len(values)}
        (tmp_path / "manifest.json").write_text(json.dumps(dict(files=files, source="fixture", kaggle_version=2,
                                                               license="fixture")))

    write()
    return tmp_path, rows, write


def test_etl_reproducible_and_kpis_at_correct_grain(dataset):
    root, _, _ = dataset
    first = build(root)
    second = build(root)
    for field in ("counts", "kpis", "geolocation", "chronology", "invalid_timestamps", "review_scores"):
        assert first[field] == second[field]
    kpi = second["kpis"]
    assert kpi["total_orders"] == 6
    assert kpi["delivered_orders"] == 5
    assert kpi["on_time_eligible_orders"] == 2 and kpi["on_time_rate"] == 0.5
    assert kpi["excluded_delivery_timestamp"] == 2
    assert kpi["excluded_delivery_chronology"] == 1
    assert kpi["avg_delivery_days"] == pytest.approx(3.125)
    assert kpi["avg_delay_days"] == 1
    assert kpi["freight_cost_brl"] == 6 and kpi["freight_to_product_value_ratio"] == pytest.approx(0.1)
    assert second["invalid_timestamps"] == [
        {"source_table": "orders", "column_name": "order_delivered_customer_date", "rows": 1}
    ]
    assert second["review_repeated_id_rows"] == 1
    assert second["payment_coverage"]["exact_differences"] == 0
    with duckdb.connect(str(root / "processed/olist_analytics.duckdb"), read_only=True) as db:
        assert db.execute("""SELECT zip_prefix, city, latitude, longitude, source_rows, distinct_observations
                             FROM dim_geolocation""").fetchone() == ("01234", "Alpha", -24, -47, 3, 2)
        assert db.execute("SELECT count(*) FROM source_geolocation").fetchone() == (3,)
        assert db.execute("SELECT count(*) FROM fact_reviews").fetchone() == (2,)
        assert db.execute("""SELECT seller_id, associated_orders FROM seller_associated_performance
                             ORDER BY seller_id""").fetchall() == [("s1", 1), ("s2", 1)]
        assert db.execute("SELECT source_row FROM invalid_timestamps").fetchone() == (6,)


@pytest.mark.parametrize("violation", ["duplicate_review_key", "orphan_order_item"])
def test_integrity_failure_preserves_published_snapshot(dataset, violation):
    root, rows, write = dataset
    build(root)
    database = root / "processed/olist_analytics.duckdb"
    previous = database.read_bytes()
    if violation == "duplicate_review_key":
        rows["order_reviews"].append(rows["order_reviews"][0])
    else:
        rows["order_items"].append(("missing", 1, "p", "s1", "2020-01-01 12:00:00", 10, 1))
    write()
    with pytest.raises((ValueError, duckdb.ConstraintException)):
        build(root)
    assert database.read_bytes() == previous


def test_olist_api_filters_preserve_order_and_item_grains(dataset):
    root, rows, write = dataset
    seller_ids = {"s1": "a" * 32, "s2": "b" * 32}
    rows["sellers"] = [(seller_ids[seller], *fields) for seller, *fields in rows["sellers"]]
    rows["order_items"] = [
        (order, line, product, seller_ids[seller], *fields)
        for order, line, product, seller, *fields in rows["order_items"]
    ]
    write()
    build(root)
    app = FastAPI()
    app.include_router(olist_router(root / "processed/olist_analytics.duckdb"))

    with TestClient(app) as client:
        def get(endpoint, params=None):
            response = client.get(f"/api/olist/{endpoint}", params=params)
            assert response.status_code == 200
            return response.json()

        baseline = get("overview")
        assert baseline["delivery"]["total_orders"] == 6
        assert sum(row["orders"] for row in baseline["order_statuses"]) == 6
        assert baseline["lineage"]["classification"] == "HISTORICAL"
        assert baseline["lineage"]["domain"] == "olist"
        assert baseline["lineage"]["snapshot_id"] == get("filters")["lineage"]["snapshot_id"]
        assert baseline["delivery"]["on_time_rate"] == 0.5
        assert baseline["freight"]["freight_brl"] == "6.00"
        assert baseline["reviews"] == [
            {"review_score": 3, "review_rows": 1}, {"review_score": 5, "review_rows": 1},
        ]
        filters = {"date_from": "2020-01-01", "date_to": "2020-01-01", "customer_state": "SP",
                   "seller_state": "SP", "order_status": "delivered", "seller_id": seller_ids["s1"]}
        filtered = get("overview", filters)
        assert filtered["delivery"]["total_orders"] == 1
        assert filtered["order_months"] == [{"month": "2020-01", "orders": 1}]
        assert filtered["order_statuses"] == [{"status": "delivered", "orders": 1}]
        assert sum(row["item_rows"] for row in filtered["product_categories"]) == 2
        assert filtered["freight"]["item_rows"] == 2
        assert filtered["freight"]["freight_brl"] == "3.00"
        assert get("delivery-performance", filters)["summary"] == filtered["delivery"]
        assert get("freight", filters)["summary"] == filtered["freight"]
        assert get("geography", filters)["customer_states"][0]["total_orders"] == 1
        assert get("geography", filters)["seller_states"][0]["total_orders"] == 1
        sellers = get("sellers", {"limit": 1, "offset": 1})
        assert sellers["total"] == 2
        assert sellers["items"][0]["seller_id"] == seller_ids["s2"]
        assert get("filters", {"seller_prefix": "aa", "seller_state": "SP"})["sellers"] == [
            {"seller_id": seller_ids["s1"], "state": "SP"},
        ]
        empty = get("overview", {**filters, "order_status": "canceled"})
        assert empty["delivery"]["total_orders"] == 0
        assert empty["delivery"]["on_time_rate"] is None
        assert empty["freight"]["freight_brl"] is None
        assert client.get("/api/olist/overview", params={
            "date_from": "2020-01-02", "date_to": "2020-01-01",
        }).status_code == 422


def test_olist_api_missing_snapshot_is_actionable(tmp_path):
    database = tmp_path / "missing.duckdb"
    app = FastAPI()
    app.include_router(olist_router(database))
    with TestClient(app) as client:
        response = client.get("/api/olist/overview")
    assert response.status_code == 503
    assert "Run the Olist ETL" in response.json()["detail"]
    assert not database.exists()
