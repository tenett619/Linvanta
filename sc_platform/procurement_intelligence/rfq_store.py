"""Versioned, local RFQ persistence. The transaction and its revision share one lock."""
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field, field_validator

from .rfq import Comparison, Decision, Quotation, Requirement, RfqModel, Text, compare

APP_ID = 0x4C4E5652  # LNVR
SCHEMA_VERSION = 1
# Legacy descriptions can carry a buyer reference before the middle-dot separator.
BUYER_REFERENCE = re.compile(r"^(?:(SYNTHETIC)\s+)?(RFQ-[A-Z0-9]+(?:-[A-Z0-9]+)*)\s+·\s+(.+)$", re.I | re.S)
INTERNAL_ID = re.compile(r"RFQ-[A-F0-9]{32}", re.I)
Status = Literal["Draft", "Sent", "Quotes Received", "Evaluated", "Awarded", "Closed"]
STATUSES = ("Draft", "Sent", "Quotes Received", "Evaluated", "Awarded", "Closed")


class Details(RfqModel):
    requirement: Requirement
    as_of: date = Field(le=date.max - timedelta(days=3650))
    expected_suppliers: list[Text] = Field(default_factory=list, max_length=50)

    @field_validator("expected_suppliers")
    @classmethod
    def unique_suppliers(cls, values):
        if len({s.casefold() for s in values}) != len(values):
            raise ValueError("Expected supplier names must be unique")
        return values


class StatusChange(RfqModel):
    status: Status


class StoreError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def json_value(value):
    return json.dumps(value, ensure_ascii=False)


def parse(row):
    record = dict(row)
    record.update(json.loads(record.pop("details")))
    record["decision"] = json.loads(record["decision"]) if record["decision"] else None
    return record


class RfqStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self):
        # Do not follow a redirected RFQ database to another application database.
        if self.path.is_symlink() or (self.path.exists() and self.path.stat().st_nlink != 1):
            raise StoreError(503, "RFQ storage cannot be a linked database")
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            self.initialize(db)
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def initialize(db):
        identity = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if identity == APP_ID and version == SCHEMA_VERSION:
            return
        if identity or version or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
            raise StoreError(503, "Unsupported or foreign RFQ database; no migration was attempted")
        db.execute("""CREATE TABLE rfqs (
            id TEXT PRIMARY KEY, details TEXT NOT NULL, source TEXT NOT NULL,
            status TEXT NOT NULL, version INTEGER NOT NULL,
            decision TEXT, archived_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE quote_revisions (
            rfq_id TEXT NOT NULL REFERENCES rfqs(id), quote_id TEXT NOT NULL,
            revision INTEGER NOT NULL, recorded_at TEXT NOT NULL,
            source TEXT NOT NULL, payload TEXT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0, 1)),
            PRIMARY KEY (rfq_id, quote_id, revision)
        )""")
        db.execute("""CREATE UNIQUE INDEX active_rfq_quote
            ON quote_revisions (rfq_id, quote_id) WHERE active = 1""")
        db.execute(f"PRAGMA application_id = {APP_ID}")
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def record(db, rfq_id, version=None, *, editable=True):
        row = db.execute("SELECT * FROM rfqs WHERE id = ?", (rfq_id,)).fetchone()
        if row is None:
            raise StoreError(404, "RFQ not found")
        rfq = parse(row)
        if version is not None:
            if rfq["version"] != version:
                raise StoreError(409, "RFQ has changed. Reopen it before saving again.")
            if rfq["archived_at"] or editable and rfq["status"] == "Closed":
                raise StoreError(409, "Archived and closed RFQs cannot be edited")
        return rfq

    @staticmethod
    def quotes(db, rfq_id, *, active_only=False):
        sql = "SELECT * FROM quote_revisions WHERE rfq_id = ?"
        if active_only:
            sql += " AND active = 1"
        rows = db.execute(sql + " ORDER BY quote_id, revision DESC", (rfq_id,))
        return [dict(quotation=json.loads(row["payload"]), revision=row["revision"],
                     recorded_at=row["recorded_at"], source=row["source"], active=bool(row["active"])) for row in rows]

    @staticmethod
    def comparison(rfq, active, decision=None):
        return compare(Comparison(requirement=rfq["requirement"], as_of=rfq["as_of"],
                                  quotations=[entry["quotation"] for entry in active], decision=decision))["results"]

    @staticmethod
    def summary(rfq, active):
        replied = {entry["quotation"]["supplier"].casefold() for entry in active}
        missing = [s for s in rfq["expected_suppliers"] if s.casefold() not in replied]
        decision = rfq["decision"]
        description = rfq["requirement"]["description"]
        reference = None
        match = BUYER_REFERENCE.match(description)
        if match and not INTERNAL_ID.fullmatch(match[2]):
            reference = match[2]
            description = f"{match[1]} · {match[3]}" if match[1] else match[3]
        exw = bool(active) and all(entry["quotation"]["incoterm"] == "EXW" for entry in active)
        return dict(rfq, quote_count=len(active), missing_suppliers=missing,
                    buyer_reference=reference, display_description=description,
                    date_label="Estimated Supplier Readiness Date" if exw else "Estimated Date at Named Location",
                    awarded_supplier=decision["supplier"] if decision and decision["state"] == "current"
                    and rfq["status"] in ("Awarded", "Closed") else None)

    def detail(self, db, rfq_id):
        rfq = self.record(db, rfq_id)
        history = self.quotes(db, rfq_id)
        active = [entry for entry in history if entry["active"]]
        return dict(self.summary(rfq, active), quotations=active, history=history,
                    results=self.comparison(rfq, active))

    def list(self):
        with self.connection() as db:
            rows = db.execute("SELECT * FROM rfqs ORDER BY archived_at IS NOT NULL, updated_at DESC").fetchall()
            return [self.summary(parse(row), self.quotes(db, row["id"], active_only=True)) for row in rows]

    def get(self, rfq_id):
        with self.connection() as db:
            return self.detail(db, rfq_id)

    def create(self, details, quotations=(), *, source="USER_ENTERED"):
        rfq_id = "RFQ-" + uuid4().hex.upper()
        details = details.model_dump(mode="json")
        stamp = now()
        with self.connection() as db:
            db.execute("""INSERT INTO rfqs(id, details, source, status, version, created_at, updated_at)
                          VALUES (?, ?, ?, 'Draft', 1, ?, ?)""",
                       (rfq_id, json_value(details), source, stamp, stamp))
            for quote in quotations:
                self.insert_quote(db, rfq_id, quote, 1, source)
            return self.detail(db, rfq_id)

    @staticmethod
    def insert_quote(db, rfq_id, quote, revision, source):
        db.execute("INSERT INTO quote_revisions VALUES (?, ?, ?, ?, ?, ?, 1)",
                   (rfq_id, quote.id, revision, now(), source, quote.model_dump_json()))

    @staticmethod
    def update(db, rfq, *, details=None):
        if details is None:
            details = {key: rfq[key] for key in ("requirement", "as_of", "expected_suppliers")}
        db.execute("""UPDATE rfqs SET details=?, status=?, decision=?, archived_at=?,
                      updated_at=?, version=version+1 WHERE id=?""",
                   (json_value(details), rfq["status"], json_value(rfq["decision"]) if rfq["decision"] else None,
                    rfq["archived_at"], now(), rfq["id"]))

    @staticmethod
    def invalidate(rfq, active):
        if rfq["decision"]:
            rfq["decision"]["state"] = "needs_review"
        if rfq["status"] in ("Evaluated", "Awarded") or (rfq["status"] == "Quotes Received" and not active):
            rfq["status"] = "Quotes Received" if active else "Sent"

    def edit(self, rfq_id, version, details):
        with self.connection() as db:
            rfq = self.record(db, rfq_id, version)
            prior = self.quotes(db, rfq_id)
            details = details.model_dump(mode="json")
            if prior and rfq["requirement"]["uom"] != details["requirement"]["uom"]:
                raise StoreError(422, "Start a new RFQ to change the UOM after a quotation exists")
            if any(details[key] != rfq[key] for key in ("requirement", "as_of", "expected_suppliers")):
                self.invalidate(rfq, any(entry["active"] for entry in prior))
                self.update(db, rfq, details=details)
            return self.detail(db, rfq_id)

    def save_quote(self, rfq_id, version, quote, *, quote_id=None):
        with self.connection() as db:
            rfq = self.record(db, rfq_id, version)
            if quote_id is None:
                quote = quote.model_copy(update={"id": uuid4().hex})
                revision = 1
            else:
                if quote.id != quote_id:
                    raise StoreError(422, "Quotation ID must match the revision target")
                prior = next((entry for entry in self.quotes(db, rfq_id, active_only=True)
                              if entry["quotation"]["id"] == quote_id), None)
                if prior is None:
                    raise StoreError(404, "Active quotation not found")
                if prior["quotation"]["supplier"].casefold() != quote.supplier.casefold():
                    raise StoreError(422, "A quotation revision must retain the same supplier")
                revision = self.deactivate_quote(db, rfq_id, quote_id) + 1
            self.insert_quote(db, rfq_id, quote, revision, "USER_ENTERED")
            self.invalidate(rfq, active=True)
            # detail validates the entire active set before the transaction commits.
            self.update(db, rfq)
            return self.detail(db, rfq_id)

    @staticmethod
    def deactivate_quote(db, rfq_id, quote_id):
        row = db.execute("""UPDATE quote_revisions SET active = 0
                            WHERE rfq_id = ? AND quote_id = ? AND active = 1 RETURNING revision""",
                         (rfq_id, quote_id)).fetchone()
        if row is None:
            raise StoreError(404, "Active quotation not found")
        return row[0]

    def remove_quote(self, rfq_id, version, quote_id):
        with self.connection() as db:
            rfq = self.record(db, rfq_id, version)
            self.deactivate_quote(db, rfq_id, quote_id)
            self.invalidate(rfq, self.quotes(db, rfq_id, active_only=True))
            self.update(db, rfq)
            return self.detail(db, rfq_id)

    def decide(self, rfq_id, version, decision):
        with self.connection() as db:
            rfq = self.record(db, rfq_id, version)
            active = self.quotes(db, rfq_id, active_only=True)
            self.comparison(rfq, active, decision)
            selection = next(entry for entry in active if entry["quotation"]["id"] == decision.quote_id)
            rfq["decision"] = dict(decision.model_dump(), state="current", revision=selection["revision"],
                                   supplier=selection["quotation"]["supplier"], recorded_at=now())
            if rfq["status"] == "Awarded":
                rfq["status"] = "Evaluated"
            self.update(db, rfq)
            return self.detail(db, rfq_id)

    def change_status(self, rfq_id, version, status):
        with self.connection() as db:
            rfq = self.record(db, rfq_id, version)
            if STATUSES.index(status) != STATUSES.index(rfq["status"]) + 1:
                raise StoreError(409, "Status changes must follow the RFQ workflow in sequence")
            if status in ("Quotes Received", "Evaluated") and not self.quotes(db, rfq_id, active_only=True):
                raise StoreError(409, "At least one active quotation is required")
            if status == "Awarded" and (not rfq["decision"] or rfq["decision"]["state"] != "current"):
                raise StoreError(409, "Record or re-evaluate the buyer decision before awarding")
            rfq["status"] = status
            self.update(db, rfq)
            return self.detail(db, rfq_id)

    def archive(self, rfq_id, version):
        with self.connection() as db:
            rfq = self.record(db, rfq_id, version, editable=False)
            rfq["archived_at"] = now()
            self.update(db, rfq)
            return self.detail(db, rfq_id)
