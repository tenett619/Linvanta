import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import IntegrationError

APPLICATION_ID = 0x4C494E56
SCHEMA = """
CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY,
    site TEXT NOT NULL,
    company TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    state TEXT NOT NULL CHECK (state IN ('running', 'success', 'failed')),
    error TEXT,
    currency TEXT
);
CREATE INDEX IF NOT EXISTS sync_scope ON sync_runs(site, company, id);
CREATE TABLE IF NOT EXISTS items (
    snapshot_id INTEGER NOT NULL REFERENCES sync_runs(id),
    sku TEXT NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, sku)
);
CREATE TABLE IF NOT EXISTS warehouses (
    snapshot_id INTEGER NOT NULL REFERENCES sync_runs(id),
    warehouse_id TEXT NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, warehouse_id)
);
CREATE TABLE IF NOT EXISTS balances (
    snapshot_id INTEGER NOT NULL,
    sku TEXT NOT NULL,
    warehouse_id TEXT NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, sku, warehouse_id),
    FOREIGN KEY (snapshot_id, sku) REFERENCES items(snapshot_id, sku),
    FOREIGN KEY (snapshot_id, warehouse_id) REFERENCES warehouses(snapshot_id, warehouse_id)
);
CREATE TABLE IF NOT EXISTS reorder_policies (
    snapshot_id INTEGER NOT NULL,
    document_id TEXT NOT NULL,
    sku TEXT NOT NULL,
    warehouse_id TEXT NOT NULL,
    record TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, document_id),
    FOREIGN KEY (snapshot_id, sku) REFERENCES items(snapshot_id, sku),
    FOREIGN KEY (snapshot_id, warehouse_id) REFERENCES warehouses(snapshot_id, warehouse_id)
);
"""


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class SnapshotStore:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def connection(self, *, write=False):
        connection = None
        try:
            if write:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                connection = sqlite3.connect(self.path)
            else:
                connection = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            application_id = connection.execute("PRAGMA application_id").fetchone()[0]
            if application_id != APPLICATION_ID:
                has_tables = connection.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
                if not write or application_id != 0 or has_tables:
                    raise IntegrationError("storage_configuration")
                for statement in SCHEMA.strip().split(";"):
                    if statement.strip():
                        connection.execute(statement)
                connection.execute(f"PRAGMA application_id={APPLICATION_ID}")
            yield connection
            connection.commit()
        except (sqlite3.Error, OSError):
            raise IntegrationError("storage_unavailable") from None
        finally:
            if connection is not None:
                connection.close()

    def start(self, site, company):
        with self.connection(write=True) as db:
            return db.execute(
                "INSERT INTO sync_runs(site,company,started_at,state) VALUES (?,?,?,'running')",
                (site, company, timestamp()),
            ).lastrowid

    def fail(self, run_id, category):
        with self.connection(write=True) as db:
            db.execute(
                "UPDATE sync_runs SET state='failed', finished_at=?, error=? WHERE id=? AND state='running'",
                (timestamp(), category, run_id),
            )

    def publish(self, run_id, snapshot):
        with self.connection(write=True) as db:
            db.executemany("INSERT INTO items VALUES (?,?,?)", (
                (run_id, row.sku, row.model_dump_json()) for row in snapshot.items
            ))
            db.executemany("INSERT INTO warehouses VALUES (?,?,?)", (
                (run_id, row.document_id, row.model_dump_json()) for row in snapshot.warehouses
            ))
            db.executemany("INSERT INTO balances VALUES (?,?,?,?)", (
                (run_id, row.sku, row.warehouse_id, row.model_dump_json()) for row in snapshot.balances
            ))
            db.executemany("INSERT INTO reorder_policies VALUES (?,?,?,?,?)", (
                (run_id, row.document_id, row.sku, row.warehouse_id, row.model_dump_json()) for row in snapshot.policies
            ))
            result = db.execute(
                "UPDATE sync_runs SET state='success', finished_at=?, currency=? WHERE id=? AND state='running'",
                (timestamp(), snapshot.currency, run_id),
            )
            if result.rowcount != 1:
                raise IntegrationError("invalid_sync_state")

    def status(self, site, company):
        if not self.path.exists():
            return None, None
        with self.connection() as db:
            latest = self._run(db, site, company)
            success = self._run(db, site, company, successful=True)
            return latest, success

    @staticmethod
    def _run(db, site, company, *, successful=False):
        condition = " AND state='success'" if successful else ""
        return db.execute(
            "SELECT id,started_at,finished_at,state,error,currency FROM sync_runs "
            "WHERE site=? AND company=?" + condition + " ORDER BY id DESC LIMIT 1",
            (site, company),
        ).fetchone()

    def page(self, site, company, *, policies, sku, warehouse, offset, limit, snapshot_id=None):
        if not self.path.exists():
            raise IntegrationError("snapshot_unavailable")
        table = "reorder_policies" if policies else "balances"
        with self.connection() as db:
            if snapshot_id is None:
                run = self._run(db, site, company, successful=True)
            else:
                run = db.execute(
                    "SELECT id,started_at,finished_at,state,error,currency FROM sync_runs "
                    "WHERE site=? AND company=? AND state='success' AND id=?",
                    (site, company, snapshot_id),
                ).fetchone()
            if run is None:
                raise IntegrationError("snapshot_unavailable")
            latest = self._run(db, site, company)
            params = [run["id"]]
            conditions = ["r.snapshot_id=?"]
            for column, value in (("sku", sku), ("warehouse_id", warehouse)):
                if value is not None:
                    conditions.append(f"r.{column}=?")
                    params.append(value)
            where = " AND ".join(conditions)
            total = db.execute(f"SELECT count(*) FROM {table} r WHERE {where}", params).fetchone()[0]
            rows = db.execute(
                f"SELECT r.record, i.record, w.record FROM {table} r "
                "JOIN items i USING(snapshot_id, sku) JOIN warehouses w USING(snapshot_id, warehouse_id) "
                f"WHERE {where} ORDER BY r.sku,r.warehouse_id,r.rowid LIMIT ? OFFSET ?",
                [*params, limit, offset],
            )
            return run, latest, total, [
                dict(json.loads(record), item=json.loads(item), warehouse=json.loads(warehouse_record))
                for record, item, warehouse_record in rows
            ]
