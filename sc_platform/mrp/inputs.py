"""Manifest-verified CSV adapter. All planning observations stop before the cutoff."""

import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
import json
from pathlib import Path

from .contracts import Demand, Item, Supply

ROOT = Path(__file__).resolve().parents[2] / "data" / "manufacturing_synthetic"
DATASET = ROOT / "v1"
RESULTS = ROOT / "evaluation" / "results_v1"
D = Decimal


def records(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def load_dataset(directory=DATASET):
    manifest_bytes = (directory / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    if manifest["classification"] != "SYNTHETIC":
        raise ValueError("MRP v1 requires the synthetic manufacturing cohort")
    for name, detail in manifest["files"].items():
        if sha256((directory / name).read_bytes()).hexdigest() != detail["sha256"]:
            raise ValueError(f"Dataset integrity failure: {name}")
    tables = {name[:-4]: records(directory / name) for name in manifest["files"] if name.endswith(".csv")}
    return tables, manifest, sha256(manifest_bytes).hexdigest()


def options():
    tables, manifest, digest = load_dataset()
    return dict(dataset=manifest["dataset_id"], classification="SYNTHETIC",
                dataset_hash=digest, default_start="2026-05-18",
                finished_products=[dict(sku=r["id"], name=r["name"], uom=r["stock_uom"])
                                   for r in tables["items"] if r["item_type"] == "finished_good"],
                start_min="2026-05-18", start_max="2026-11-09")


def prepare(request, directory=DATASET, results=RESULTS):
    tables, manifest, digest = load_dataset(directory)
    start = request.start_date
    if start < date.fromisoformat(manifest["start"]) or start > date.fromisoformat(manifest["end"]):
        raise ValueError("Planning cutoff is outside the observed dataset")
    selected = request.finished_products or sorted(r["sku"] for r in tables["boms"])
    catalog = {r["id"]: r for r in tables["items"]}
    if any(s not in {r["sku"] for r in tables["boms"]} for s in selected):
        raise ValueError("Unknown finished product")
    if any(s not in catalog for s in [*request.safety_stock, *request.allocated_stock]):
        raise ValueError("Unknown stock assumption SKU")
    on_hand = defaultdict(D)
    for r in tables["inventory_movements"]:
        if date.fromisoformat(r["posting_date"]) < start:
            on_hand[r["sku"]] += D(r["qty_delta"])

    # The source file has no cancellations or stock reservation fields.
    # Only explicit external allocations are deducted. In-plan WO demand remains gross.
    suppliers = {r["id"]: r for r in tables["suppliers"]}
    po = {r["id"]: r for r in tables["purchase_orders"] if date.fromisoformat(r["order_date"]) < start}
    pr_dates = {r["id"]: date.fromisoformat(r["posting_date"]) for r in tables["purchase_receipts"]}
    received = defaultdict(D)
    for r in tables["receipt_lines"]:
        if pr_dates[r["receipt_id"]] < start:
            received[r["purchase_line_id"]] += D(r["qty"])
    lead_events = defaultdict(list)
    for p in po.values():
        lines = [r for r in tables["purchase_lines"] if r["order_id"] == p["id"]]
        if lines and all(received[r["id"]] >= D(r["qty"]) for r in lines):
            dates = [pr_dates[r["receipt_id"]] for r in tables["receipt_lines"]
                     if r["purchase_line_id"] in {x["id"] for x in lines} and pr_dates[r["receipt_id"]] < start]
            lead_events[p["supplier_id"]].append((max(dates) - date.fromisoformat(p["order_date"])).days)
    items = []
    for sku, r in sorted(catalog.items()):
        supplier = r["supplier_id"] or None
        leads = lead_events[supplier]
        lead = (D(sum(leads)) / len(leads)).to_integral_value(rounding=ROUND_CEILING) if leads else D(
            suppliers[supplier]["quoted_lead_days"] if supplier else 0)
        items.append(Item(sku=sku, uom=r["stock_uom"], warehouse=r["warehouse_id"],
                          kind="finished" if r["item_type"] == "finished_good" else "raw",
                          on_hand=on_hand[sku], allocated=request.allocated_stock.get(sku, D(0)),
                          safety_stock=request.safety_stock.get(sku, D(0)), supplier=supplier,
                          lead_days=int(lead), lead_samples=len(leads),
                          lead_basis="Completed PO final lead days before cutoff" if leads else "Quoted supplier lead days"))
    supplies = []
    for r in tables["purchase_lines"]:
        if r["order_id"] in po and D(r["qty"]) > received[r["id"]]:
            supplies.append(Supply(id=r["id"], sku=r["sku"], due=r["promised_date"],
                                   ordered=r["qty"], received=received[r["id"]]))
    completed = defaultdict(D)
    for r in tables["manufacturing_entries"]:
        if date.fromisoformat(r["posting_date"]) < start:
            completed[r["work_order_id"]] += D(r["output_qty"])
    requirements, warnings = [], []
    for r in tables["work_orders"]:
        if date.fromisoformat(r["start_date"]) >= start:
            continue
        remaining = D(r["planned_qty"]) - completed[r["id"]]
        if remaining <= 0:
            continue
        due = date.fromisoformat(r["planned_finish"])
        if due < start:
            if not request.reschedule_overdue_work:
                raise ValueError("Open overdue Work Orders require an explicit reschedule-to-start assumption")
            warnings.append(f"Assumed overdue WO receipt in first week: {r['id']}")
            due = start
        supplies.append(Supply(id=r["id"], sku=r["sku"], due=due, ordered=remaining))
        # Charge remaining firm material once, conservatively at the first planning week.
        for m in tables["work_order_materials"]:
            if m["work_order_id"] == r["id"]:
                requirements.append(dict(sku=m["sku"], finished=r["sku"], week=start,
                                         qty=D(m["qty"]) * remaining / D(r["planned_qty"]),
                                         uom=m["stock_uom"], work_order=r["id"]))

    forecast = {}
    forecast_hash = None
    if request.demand_policy == "consume_forecast":
        evaluation = json.loads((results / "evaluation_manifest.json").read_text())
        artifact = (results / "actual_vs_predicted.csv").read_bytes()
        forecast_hash = sha256(artifact).hexdigest()
        if (evaluation["dataset_manifest_sha256"] != digest or
                forecast_hash != evaluation["files"]["actual_vs_predicted.csv"]):
            raise ValueError("Forecast provenance/integrity does not match dataset")
        for r in records(results / "actual_vs_predicted.csv"):
            if (r["target"] == "finished_demand" and r["model"] == request.forecast_model
                    and r["forecast_origin"] == str(start) and int(r["horizon_weeks"]) == request.horizon_weeks
                    and r["sku"] in selected):
                if date.fromisoformat(r["train_through"]) >= start:
                    raise ValueError("Forecast training includes planning future")
                forecast[r["sku"]] = D(r["forecast"]) / request.horizon_weeks
        if set(forecast) != set(selected):
            raise ValueError("No complete published forecast at this origin and horizon")
        if request.horizon_weeks == 4:
            warnings.append("Published four-week forecast totals are spread uniformly across four weekly buckets")
    orders = {r["id"]: r for r in tables["sales_orders"] if date.fromisoformat(r["order_date"]) < start}
    dn_dates = {r["id"]: date.fromisoformat(r["posting_date"]) for r in tables["delivery_notes"]}
    delivered = defaultdict(D)
    for r in tables["delivery_lines"]:
        if dn_dates[r["delivery_id"]] < start:
            delivered[r["sales_line_id"]] += D(r["qty"])
    demands = {(s, start + timedelta(weeks=w)): dict(sku=s, week=start + timedelta(weeks=w),
                                                   forecast=forecast.get(s, D(0)), confirmed=D(0),
                                                   delivered=D(0), backlog=D(0))
               for s in selected for w in range(request.horizon_weeks)}
    for r in tables["sales_lines"]:
        if r["order_id"] not in orders or r["sku"] not in selected:
            continue
        due = date.fromisoformat(orders[r["order_id"]]["requested_date"])
        if due < start:
            demands[r["sku"], start]["backlog"] += D(r["qty"]) - delivered[r["id"]]
        else:
            week = due - timedelta(days=due.weekday())
            if (r["sku"], week) in demands:
                demands[r["sku"], week]["confirmed"] += D(r["qty"])
                demands[r["sku"], week]["delivered"] += delivered[r["id"]]
    provenance = dict(classification="SYNTHETIC", source="Frozen manufacturing CSVs",
                      dataset=manifest["dataset_id"], dataset_hash=digest,
                      forecast_hash=forecast_hash, as_of=str(start - timedelta(days=1)),
                      inventory_basis="Physical movement replay strictly before planning start",
                      snapshot_id=None, extraction_timestamp=None)
    assumptions = [
        "No cancellation or reservation fields in v1 CSVs; no cancellations inferred. Allocations are explicit external inputs.",
        "Firm remaining WO materials are required in the first planning week and are not reserved again.",
        "Existing Work Order material commitments for all products remain in scope when selecting new finished-product demand.",
        "Receipts due within a week become usable on the next Monday; overdue POs excluded without revised ETA.",
        "Lot-for-lot, whole Nos or 0.001 Kg/Meter. No MOQ, scrap, capacity or multi-level BOM.",
        f"New production lead time is an explicit {request.production_lead_days}-calendar-day assumption.",
        "Unapproved planned receipts make a conditional projection; firm-only balances show uncovered exposure.",
    ]
    return (items, tables["boms"], tables["bom_lines"],
            [Demand(**r) for r in demands.values()], supplies, requirements,
            provenance, assumptions, warnings)
