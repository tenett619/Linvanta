"""Shared provenance and validation for the workspace read APIs."""

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel

MAX_SNAPSHOT_AGE = timedelta(hours=24)


class DataLineage(BaseModel):
    domain: Literal["erpnext", "olist", "demo"]
    source: str
    dataset: str
    classification: Literal["REAL", "HISTORICAL", "SYNTHETIC"]
    freshness: Literal["fresh", "stale", "historical", "fixture"]
    snapshot_id: int | str | None = None
    extracted_at: datetime | None = None
    as_of: date | None = None
    coverage_start: date | None = None
    coverage_end: date | None = None
    coverage_basis: str | None = None
    company: str | None = None
    currency: str | None = None
    record_count: int
    record_unit: str


def snapshot_freshness(extracted_at, *, is_latest):
    if not is_latest:
        return "historical"
    return "stale" if datetime.now(timezone.utc) - extracted_at >= MAX_SNAPSHOT_AGE else "fresh"


def erp_classification(company):
    return "SYNTHETIC" if company == "Linvanta Test Company" else "REAL"


def check(code, label, count, *, unavailable=False):
    return {"code": code, "label": label, "count": count,
            "status": "unavailable" if unavailable else "warning" if count else "pass"}


def coverage(values):
    dates = [value for value in values if isinstance(value, date)]
    return min(dates, default=None), max(dates, default=None)


def missing_months(observed, start, end):
    if not start or not end:
        return []
    months = {value[:7] for value in observed}
    first = start.year * 12 + start.month - 1
    last = end.year * 12 + end.month - 1
    return [key for index in range(first, last + 1)
            if (key := f"{index // 12:04}-{index % 12 + 1:02}") not in months]


def record_checks(rows, *, keys, required=(), date_fields=(), units=None):
    """Check an already-loaded record cohort at its natural key grain."""
    seen, duplicates = set(), 0
    missing = invalid = unit_conflicts = 0
    for row in rows:
        key = tuple(row.get(field) for field in keys)
        duplicates += key in seen
        seen.add(key)
        missing += any(row.get(field) is None or row.get(field) == "" for field in (*keys, *required))
        invalid += any(row.get(field) is not None and not isinstance(row[field], date) for field in date_fields)
        if units is not None and (unit := units.get(row.get("item_code"))) is not None:
            unit_conflicts += row.get("stock_uom") not in (None, unit)
    result = [
        check("missing_values", "Rows missing required values", missing),
        check("duplicate_keys", "Repeated record keys", duplicates),
    ]
    if date_fields:
        result.append(check("invalid_dates", "Rows with invalid dates", invalid))
    if units is not None:
        result.append(check("inconsistent_units", "Rows with a different stock UOM than the item master", unit_conflicts))
    return result
