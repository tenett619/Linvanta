"""Publish validated snapshots transactionally and retain successful history."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from .schema import TABLES
from .transform import QualityError

OUTPUT = Path(__file__).resolve().parents[2] / "data" / "erpnext_analytics" / "erpnext_analytics.duckdb"
SCHEMA_VERSION = 1
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def fingerprint(tables):
    payload = {
        table: [rows[key] for key in sorted(rows)] for table, rows in tables.items()
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def publish(path, *, site, company, started, finished, tables, counts, checks):
    import duckdb

    digest = fingerprint(tables)
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as db:
        db.begin()
        try:
            existing_tables = {row[0] for row in db.execute("SHOW TABLES").fetchall()}
            if existing_tables and "erpnext_analytics_schema" not in existing_tables:
                raise QualityError("Destination is not an ERPNext analytics database")
            if not existing_tables:
                initialize(db)
            if db.execute("SELECT version FROM erpnext_analytics_schema").fetchall() != [(SCHEMA_VERSION,)]:
                raise QualityError("Unsupported ERPNext analytics schema version")
            latest = db.execute(
                "SELECT snapshot_id, content_sha256, epoch_us(extracted_at) FROM etl_runs WHERE source_site=? AND company=? "
                "ORDER BY snapshot_id DESC LIMIT 1", [site, company],
            ).fetchone()
            if latest and latest[1] == digest:
                db.rollback()
                return latest[0], False
            elapsed = finished - EPOCH
            extracted_us = (elapsed.days * 86400 + elapsed.seconds) * 1_000_000 + elapsed.microseconds
            if latest and extracted_us <= latest[2]:
                raise QualityError("A newer extraction has already been published for this scope")
            snapshot_id = db.execute("SELECT coalesce(max(snapshot_id), 0) + 1 FROM etl_runs").fetchone()[0]
            db.execute("INSERT INTO etl_runs VALUES (?, ?, ?, ?, ?, ?, ?)",
                       [snapshot_id, site, company, started, finished, (finished-started).total_seconds(), digest])
            for table, columns in TABLES.items():
                rows = tables[table].values()
                if rows:
                    placeholders = ", ".join(["?"] * (len(columns) + 1))
                    db.executemany(f"INSERT INTO {table} VALUES ({placeholders})",
                                   [[snapshot_id, *(row[column] for column in columns)] for row in rows])
            db.executemany("INSERT INTO source_record_counts VALUES (?, ?, ?, ?)",
                           [[snapshot_id, doctype, *pair] for doctype, pair in counts.items()])
            db.executemany("INSERT INTO data_quality_results VALUES (?, ?, ?, ?)",
                           [[snapshot_id, name, "pass", value] for name, value in checks.items()])
            db.commit()
        except BaseException:
            db.rollback()
            raise
    return snapshot_id, True


def initialize(db):
    db.execute("""
        CREATE TABLE erpnext_analytics_schema (version INTEGER PRIMARY KEY);
        INSERT INTO erpnext_analytics_schema VALUES (1);
        CREATE TABLE etl_runs (
            snapshot_id BIGINT PRIMARY KEY, source_site VARCHAR NOT NULL, company VARCHAR NOT NULL,
            extraction_started_at TIMESTAMPTZ NOT NULL, extracted_at TIMESTAMPTZ NOT NULL,
            extraction_seconds DOUBLE NOT NULL, content_sha256 VARCHAR NOT NULL
        );
        CREATE TABLE source_record_counts (
            snapshot_id BIGINT REFERENCES etl_runs(snapshot_id), doctype VARCHAR,
            extracted_count BIGINT NOT NULL, loaded_count BIGINT NOT NULL, PRIMARY KEY (snapshot_id, doctype)
        );
        CREATE TABLE data_quality_results (
            snapshot_id BIGINT REFERENCES etl_runs(snapshot_id), check_name VARCHAR,
            status VARCHAR NOT NULL, result VARCHAR NOT NULL, PRIMARY KEY (snapshot_id, check_name)
        );
        CREATE VIEW latest_snapshots AS
        SELECT * FROM etl_runs QUALIFY row_number() OVER (
            PARTITION BY source_site, company ORDER BY snapshot_id DESC
        ) = 1;
    """)
    for table, columns in TABLES.items():
        definition = ", ".join(f'"{name}" {kind}' for name, kind in columns.items())
        db.execute(f"CREATE TABLE {table} (snapshot_id BIGINT REFERENCES etl_runs(snapshot_id), "
                   f"{definition}, PRIMARY KEY (snapshot_id, name))")
