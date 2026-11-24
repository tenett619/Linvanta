from datetime import date, datetime, timedelta, timezone

from sc_platform.lineage import missing_months, record_checks, snapshot_freshness


def test_record_checks_count_missing_duplicate_date_and_unit_independently():
    rows = [
        {"item_code": "A", "warehouse": "W", "actual_qty": 0, "day": date(2026, 1, 1), "stock_uom": "Kg"},
        {"item_code": "A", "warehouse": "W", "actual_qty": None, "day": "bad", "stock_uom": "Nos"},
    ]
    checks = record_checks(rows, keys=("item_code", "warehouse"), required=("actual_qty", "stock_uom"),
                           date_fields=("day",), units={"A": "Kg"})
    assert {check["code"]: (check["status"], check["count"]) for check in checks} == {
        code: ("warning", 1) for code in ("missing_values", "duplicate_keys", "invalid_dates", "inconsistent_units")
    }


def test_period_gaps_and_snapshot_freshness():
    assert missing_months(["2016-10", "2017-01"], date(2016, 10, 30), date(2017, 1, 2)) == ["2016-11", "2016-12"]
    assert missing_months([], None, None) == []
    now = datetime.now(timezone.utc)
    assert snapshot_freshness(now, is_latest=True) == "fresh"
    assert snapshot_freshness(now - timedelta(days=2), is_latest=True) == "stale"
    assert snapshot_freshness(now, is_latest=False) == "historical"
