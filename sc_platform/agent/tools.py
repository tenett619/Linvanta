"""Validated read-only tools backed by Linvanta's published snapshots."""

import json
import os
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..erpnext_analytics.load import OUTPUT
from ..erpnext_kpis.data import SnapshotUnavailable, filter_options, read_snapshot
from ..erpnext_kpis.definitions import DEFINITIONS
from ..erpnext_kpis.engine import calculate
from ..erpnext_kpis.procurement import purchase_scope, supplier_performance
from ..erpnext_kpis.rules import Filters
from ..inventory.config import IntegrationError, erpnext_scope, integration_path
from ..inventory.routes import erpnext_page
from ..inventory.storage import SnapshotStore
from ..mvp.database import DEFAULT_PATH
from .entities import match
from .evidence import coverage, open_lines, rank_risks, supplier_rows, supplier_section
from .provenance import provenance

Category = Literal["procurement", "supplier", "inventory", "warehouse", "fulfillment", "financial"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]
SnapshotId = Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PageArgs(Arguments):
    offset: Annotated[int, Field(strict=True, ge=0, le=9223372036854775807)] = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 25


class InventoryArgs(PageArgs):
    sku: Name | None = None
    warehouse: Name | None = None
    snapshot_id: SnapshotId | None = None


class AnalyticsArgs(Arguments):
    company: Name | None = None
    supplier: Name | None = None
    item: Name | None = None
    warehouse: Name | None = None
    date_from: date | None = None
    date_to: date | None = None
    snapshot_id: SnapshotId | None = None

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must be on or before date_to")
        return self


class KpiArgs(AnalyticsArgs, PageArgs):
    category: Category


class OpenOrderArgs(AnalyticsArgs, PageArgs):
    mode: Literal["all", "zero_stock", "risk"] = "all"


class EntityArgs(Arguments):
    kind: Literal["item", "supplier", "warehouse"]
    query: Name
    source: Literal["inventory", "analytics"] = "analytics"
    snapshot_id: SnapshotId | None = None
    company: Name | None = None


class Clarification(Exception):
    def __init__(self, resolution):
        self.resolution = resolution


class DefinitionArgs(Arguments):
    metric: Literal[tuple(DEFINITIONS)] | None = None
    category: Category | None = None


@dataclass(frozen=True)
class Fact:
    label: str
    value: str
    reason: str | None = None


@dataclass(frozen=True)
class Result:
    facts: list[Fact]
    source: dict | None = None
    notice: str | None = None
    entities: tuple = ()
    sections: tuple = ()
    coverage: dict | None = None


def decimal_json(value):
    return jsonable_encoder(value, custom_encoder={Decimal: lambda amount: format(amount, "f")})


def display(value, unit=""):
    if value is None:
        return "Unavailable"
    text = str(value)
    if unit != "%" and "." in text:
        whole, fraction = text.split(".", 1)
        if fraction.isdigit():
            digits = fraction.rstrip("0")
            if len(unit) == 3 and unit.isupper():
                digits = digits.ljust(2, "0")
            text = f"{whole}.{digits}" if digits else whole
    if len(unit) == 3 and unit.isupper() and "." not in text:
        text += ".00"
    return f"{text}{' ' + unit if unit else ''}"


MONEY = {
    "total_purchase_spend", "average_purchase_order_value", "outstanding_purchase_order_value",
    "purchase_price_variance", "purchase_receipt_value", "supplier_purchase_spend", "total_inventory_value",
    "inventory_valuation", "stock_in_hand", "stock_received_but_not_billed", "stock_value", "debit", "credit",
    "difference", "inventory_to_stock_in_hand_difference", "stock_value_change",
}


class Tools:
    specs = {
        "get_inventory_balances": (InventoryArgs, "Read ERPNext inventory snapshot balances. Accepts SKU, product name, or warehouse name as written by the user."),
        "get_supply_chain_kpis": (KpiArgs, "Read one analytics KPI category. Supplier gives a complete ranked comparison with denominators, fulfillment gives overdue PO counts, warehouse gives shares and concentration. Accepts entity names and ISO dates."),
        "resolve_entity": (EntityArgs, "Find a canonical item, supplier or warehouse in a named snapshot. Use the user's original search phrase. Use inventory for stock and analytics for supplier or KPI lookups."),
        "get_open_purchase_orders": (OpenOrderArgs, "Read outstanding submitted PO lines with stock matched by SKU and warehouse. Use mode zero_stock for only zero-stock lines. Use mode risk to join supplier delivery performance, POs and inventory and rank exposures within one analytics snapshot. No demand forecast is available."),
        "get_kpi_definitions": (DefinitionArgs, "Read exact KPI definitions, formulas and limitations, optionally by metric key or category."),
    }

    def __init__(self, demo_path=DEFAULT_PATH, analytics_path=OUTPUT):
        self.demo_path = demo_path
        self.analytics_path = analytics_path

    def schemas(self):
        return [{"type": "function", "function": {"name": name, "description": description,
                                                  "parameters": args.model_json_schema()}}
                for name, (args, description) in self.specs.items()]

    def run(self, name, arguments):
        return self.execute(name, self.validate(name, arguments))

    def validate(self, name, arguments):
        return self.specs[name][0].model_validate_json(arguments, strict=True)

    def execute(self, name, args):
        handlers = {
            "get_inventory_balances": self.inventory,
            "get_supply_chain_kpis": self.kpis,
            "get_kpi_definitions": self.definitions,
            "resolve_entity": self.lookup,
            "get_open_purchase_orders": self.open_orders,
        }
        return handlers[name](args)

    def catalog(self, source, company, snapshot_id, kind):
        if source == "analytics":
            options = filter_options(self.analytics_path, company, snapshot_id)
            meta, _ = read_snapshot(self.analytics_path, company=company, snapshot_id=options["snapshot_id"])
            return options[{"item": "items", "supplier": "suppliers", "warehouse": "warehouses"}[kind]], analytics_source(meta, {})
        if kind == "supplier":
            return [], None
        site, configured_company = erpnext_scope()
        if company and company != configured_company:
            raise IntegrationError("company_not_found")
        store = SnapshotStore(integration_path(self.demo_path))
        run, latest, _, _ = store.page(site, configured_company, policies=False, sku=None,
                                       warehouse=None, offset=0, limit=1, snapshot_id=snapshot_id)
        with store.connection() as db:
            table = "items" if kind == "item" else "warehouses"
            rows = [json.loads(row[0]) for row in db.execute(
                f"SELECT record FROM {table} WHERE snapshot_id=?", (run["id"],),
            )]
        if kind == "item":
            options = [{"value": row["sku"], "label": row["product"]} for row in rows]
        else:
            options = [{"value": row["document_id"], "label": row["name"]} for row in rows if not row["is_group"]]
        return options, provenance("erpnext_inventory", configured_company, run["id"], run["finished_at"],
                                   run["currency"], latest["id"] == run["id"], {})

    def lookup(self, args):
        options, source = self.catalog(args.source, args.company, args.snapshot_id, args.kind)
        resolution = self.resolve(args.kind, args.query, options)
        if source:
            source["filters"] = args.model_dump(exclude_none=True)
        return Result([Fact(args.kind.title(), resolution["candidates"][0]["value"])], source, entities=(resolution,))

    @staticmethod
    def resolve(kind, query, options):
        state, candidates = match(query, options)
        resolution = {"kind": kind, "query": query, "status": state, "candidates": candidates}
        if state != "resolved":
            raise Clarification(resolution)
        return resolution

    def prepare(self, name, args, pins):
        if isinstance(args, DefinitionArgs):
            return args, ()
        source = args.source if isinstance(args, EntityArgs) else "inventory" if isinstance(args, InventoryArgs) else "analytics"
        company = getattr(args, "company", None)
        if source == "analytics" and not company and not args.snapshot_id:
            company = os.getenv("LINVANTA_ERPNEXT_COMPANY") or None
        pin = pins.get((source, company)) or (pins.get((source, None)) if company is None else None)
        if pin and args.snapshot_id is None:
            args = args.model_copy(update={"snapshot_id": pin})
        if isinstance(args, EntityArgs):
            return args.model_copy(update={"company": company}), ()
        fields = ("sku", "warehouse") if source == "inventory" else ("item", "supplier", "warehouse")
        updates = {"company": company} if source == "analytics" and company is not None else {}
        entities = []
        for field in fields:
            query = getattr(args, field, None)
            if query is None:
                continue
            kind = "item" if field == "sku" else field
            options, meta = self.catalog(source, company, updates.get("snapshot_id", args.snapshot_id), kind)
            resolution = self.resolve(kind, query, options)
            entities.append(resolution)
            updates[field] = resolution["candidates"][0]["value"]
            updates["snapshot_id"] = meta["snapshot_id"]
        return args.model_copy(update=updates), tuple(entities)

    def inventory(self, args):
        site, company = erpnext_scope()
        page = erpnext_page(self.demo_path, site, company, **args.model_dump())
        currency = page["currency"] or ""
        facts = [Fact("Matching inventory positions", str(page["total"]))]
        for row in page["items"]:
            label = f"{row['sku']} · {row['warehouse_id']}"
            unit = row["stock_uom"]
            for key, description, suffix in (
                ("actual_qty", "Actual stock", unit), ("reserved_stock", "Reserved stock", unit),
                ("projected_qty", "Projected stock", unit), ("unreserved_on_hand_qty", "Unreserved on-hand", unit),
                ("valuation_rate", "Valuation rate", f"{currency}/{unit}"), ("stock_value", "Stock value", currency),
            ):
                facts.append(Fact(f"{label} · {description}", display(row[key], suffix),
                                  "The snapshot has no value for this field." if row[key] is None else None))
        source = provenance("erpnext_inventory", company, page["snapshot_id"], page["synchronized_at"],
                            page["currency"], not page["stale"], args.model_dump(exclude_none=True))
        counts = coverage(page["total"], len(page["items"]), args.offset, unit="inventory positions")
        notice = "No matching inventory positions in this snapshot." if not page["total"] else None
        return Result(facts, source, notice, coverage=counts)

    def kpis(self, args):
        company = args.company
        if company is None and args.snapshot_id is None:
            company = os.getenv("LINVANTA_ERPNEXT_COMPANY") or None
        snapshot, data = read_snapshot(self.analytics_path, company=company, snapshot_id=args.snapshot_id)
        filters = Filters(args.supplier, args.item, args.warehouse, args.date_from, args.date_to)
        result = calculate(data, snapshot, filters)
        category = result["categories"][args.category]
        source = analytics_source(snapshot, args.model_dump(exclude_none=True))
        if args.category == "supplier":
            rows = supplier_rows(category, data["dim_supplier"], args.supplier)
            section = supplier_section(rows, args.offset, args.limit)
            if args.supplier and section["coverage"]["eligible"]:
                section["summary"] = f"Supplier delivery performance for {args.supplier}."
            # Keep the existing fact contract for targeted questions and integrations.
            if args.supplier:
                facts = list(kpi_facts(decimal_json(category), snapshot["currency"]))
            else:
                facts = [Fact("Matching suppliers", str(len(rows))),
                         Fact("Suppliers with eligible final deliveries", str(section["coverage"]["eligible"]))]
            return Result(facts, source, sections=(section,), coverage=section["coverage"])
        if args.category == "warehouse":
            category = dict(category)
            warehouse_rows = category.get("inventory_value_by_warehouse", [])
            summary = [{key: value for key, value in row.items() if key != "stock_distribution"} for row in warehouse_rows]
            detail = [{"warehouse": row["warehouse"], "stock_distribution": row.get("stock_distribution", [])} for row in warehouse_rows]
            category["inventory_value_by_warehouse"] = summary
            category["warehouse_stock_distribution"] = detail
        facts = list(kpi_facts(decimal_json(category), snapshot["currency"]))
        page = facts[args.offset:args.offset + args.limit]
        return Result(page, source, coverage=coverage(len(facts), len(page), args.offset, unit="KPI fields"))

    def open_orders(self, args):
        company = args.company or (os.getenv("LINVANTA_ERPNEXT_COMPANY") if args.snapshot_id is None else None)
        snapshot, data = read_snapshot(self.analytics_path, company=company, snapshot_id=args.snapshot_id)
        as_of = min(args.date_to or snapshot["extracted_at"].date(), snapshot["extracted_at"].date())
        filters = Filters(args.supplier, args.item, args.warehouse, args.date_from, args.date_to)
        orders, _, _, _ = purchase_scope(data, filters, as_of)
        lines, unknown = open_lines(orders, data["fact_inventory_snapshots"], as_of)
        source = analytics_source(snapshot, args.model_dump(exclude_none=True))
        suppliers = None
        if args.mode == "risk":
            # Measure each supplier across the date cohort, independently of the
            # SKU/warehouse filter used to identify affected purchase lines.
            vendor_filters = Filters(args.supplier, None, None, args.date_from, args.date_to)
            vendor_orders, _, _, _ = purchase_scope(data, vendor_filters, as_of)
            metrics = supplier_performance(vendor_orders, data["dim_supplier"], as_of)
            suppliers = supplier_rows(metrics, data["dim_supplier"], args.supplier)
            matches = rank_risks(lines, suppliers)
        else:
            matches = [row for row in lines if row["zero_stock"]] if args.mode == "zero_stock" else lines
        rows = matches[args.offset:args.offset + args.limit]
        counts = coverage(len(matches), len(rows), args.offset, unit="risk lines" if args.mode == "risk" else "PO lines",
                          open_lines=len(lines), zero_stock_lines=sum(row["zero_stock"] for row in lines),
                          unknown_outstanding=unknown, unknown_stock=sum(row["actual"] is None for row in lines),
                          eligibility="Submitted, nonterminal PO lines with known positive outstanding quantity. "
                                      "Zero stock requires a matching SKU and warehouse with known actual stock of zero.")
        kind = {"all": "open_orders", "zero_stock": "zero_stock", "risk": "risks"}[args.mode]
        section = {"kind": kind, "rows": rows, "coverage": counts, "as_of": as_of,
                   "summary": f"{counts['zero_stock_lines']} zero-stock PO lines among {len(lines)} outstanding lines. Shortage forecast: Unavailable.",
                   "note": "Stock values are balances at snapshot extraction. Delivery status uses the stated cutoff. "
                           "The snapshot does not establish demand, stockout dates or delivery probabilities."}
        facts = [Fact("Open purchase order lines", str(len(lines))),
                 Fact("Zero-stock open purchase order lines", str(counts["zero_stock_lines"])),
                 Fact("Shortage forecast", "Unavailable", "Representative demand and confirmed future arrivals are missing.")]
        for row in rows:
            label = f"{row['po']} · {row['supplier']} · {row['sku']} · {row['warehouse']}"
            value = f"{display(row['outstanding'], row['order_uom'] or '')} outstanding · due {row['due'] or 'unknown'}"
            if row["overdue"]:
                value += " · overdue"
            if row["zero_stock"]:
                value += " · zero on-hand in this snapshot. Confirm the receipt date with the supplier."
            facts.append(Fact(label, value))
        sections = (section,)
        if suppliers is not None:
            sections += (supplier_section(suppliers, 0, args.limit),)
        return Result(facts, source, sections=sections, coverage=counts)

    def definitions(self, args):
        return Result([
            Fact(key.replace("_", " ").capitalize(), f"{row['definition']}. Formula: {row['formula']}. "
                 f"Availability: {row['null_handling']}. Limitations: {row['known_limitations']}")
            for key, row in DEFINITIONS.items()
            if (args.metric is None or key == args.metric) and (args.category is None or row["category"] == args.category)
        ])


def analytics_source(snapshot, filters):
    return provenance("erpnext_analytics", snapshot["company"], snapshot["snapshot_id"],
                      snapshot["extracted_at"].isoformat(), snapshot["currency"], snapshot["is_latest"],
                      decimal_json(filters))


def kpi_facts(value, currency, label="", key="", reason=None, uom=""):
    if isinstance(value, list):
        for entry in value:
            identity = next((entry.get(k) for k in ("supplier_name", "supplier", "warehouse", "item", "stock_uom",
                                                     "voucher_no", "stock_entry_type", "purchase_order")
                             if isinstance(entry, dict) and entry.get(k)), None)
            yield from kpi_facts(entry, currency, " · ".join(filter(None, (label, identity))), key, reason, uom)
    elif isinstance(value, dict):
        reason = value.get("reason") or reason
        uom = value.get("stock_uom") or uom
        if "value" in value:
            yield from kpi_facts(value["value"], currency, label, key, reason, uom)
        for field in sorted(value, key=lambda field: isinstance(value[field], list)):
            entry = value[field]
            if field in {"value", "status", "reason", "orders", "supplier_name",
                         "supplier", "item", "warehouse", "stock_uom", "account", "dimension_scope"}:
                continue
            description = field.replace("_", " ").capitalize()
            yield from kpi_facts(entry, currency, " · ".join(filter(None, (label, description))), field, reason, uom)
    else:
        unit = currency if key in MONEY else uom if key.endswith("_quantity") or key in {"inbound", "outbound"} else ""
        if value is not None and (key.endswith("_rate") or key in {"value_share", "warehouse_concentration", "supplier_reliability_score"}):
            value = format(Decimal(value) * 100, ".2f")
            unit = "%"
        if value is not None and ("lead_time" in key or key.endswith("_days")):
            value = format(Decimal(value), ".2f")
            unit = "days"
        yield Fact(label or "Result", display(value, unit), (reason or "No eligible observations or a required value is missing.")
                   if value is None else None)


READ_ERRORS = (IntegrationError, SnapshotUnavailable)
