"""Adapt the frozen manufacturing cohort using the existing MRP as-of stock contract."""

from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json

from ..mrp.contracts import Request as MrpRequest
from ..mrp.inputs import DATASET, RESULTS, load_dataset, prepare as prepare_mrp, records
from .contracts import Observation

D = Decimal


def options():
    tables, manifest, digest = load_dataset()
    return dict(classification="SYNTHETIC", dataset=manifest["dataset_id"], dataset_hash=digest,
                default_date="2026-11-09",
                skus=[dict(sku=r["id"], name=r["name"], uom=r["stock_uom"],
                           cohort="raw_consumption" if r["item_type"]=="raw_material" else "finished_demand")
                      for r in tables["items"]])


def prepare(request, directory=DATASET, results=RESULTS):
    tables, manifest, digest = load_dataset(directory)
    # Reuse MRP's as-of physical stock, allocations and signed partial receipt netting.
    # Restore original WO dates below; optimization never assumes overdue arrivals.
    stock, _, _, _, supplies, _, _, _, _ = prepare_mrp(
        MrpRequest(start_date=request.planning_date, horizon_weeks=1, demand_policy="orders_only",
                   reschedule_overdue_work=True, allocated_stock=request.allocated_stock), directory=directory)
    work_dates = {r["id"]: date.fromisoformat(r["planned_finish"]) for r in tables["work_orders"]}
    supplies = [s.model_copy(update={"due": work_dates[s.id]}) if s.id in work_dates else s
                for s in supplies]
    kind = "raw" if request.cohort=="raw_consumption" else "finished"
    catalog={r["id"]:r for r in tables["items"]}
    suppliers={r["id"]:r for r in tables["suppliers"]}
    target_table, field = ("weekly_consumption","consumed_qty") if kind=="raw" else ("weekly_demand","ordered_qty")
    expected={s.sku for s in stock if s.kind==kind}
    if any(s not in expected for s in [*request.selected_skus,*request.allocated_stock,*request.lead_time_override_days]):
        raise ValueError("SKU or scenario key does not belong to the selected demand cohort")
    history={s:[] for s in expected}
    earliest=request.planning_date-timedelta(weeks=request.lookback_weeks)
    for row in tables[target_table]:
        stamp=date.fromisoformat(row["week_start"])
        if earliest<=stamp<request.planning_date:
            if row["stock_uom"]!=catalog[row["sku"]]["stock_uom"]:
                raise ValueError("Historical demand UOM mismatch")
            history[row["sku"]].append((stamp,D(row[field])))
    # One final-receipt lead observation per completed PO, regardless of child count.
    leads={}
    for row in tables["supplier_lead_times"]:
        if row["final_receipt"] and date.fromisoformat(row["final_receipt"])<request.planning_date:
            entry=(row["supplier_id"],D(row["final_days"]))
            old=leads.setdefault(row["purchase_order_id"],entry)
            if old!=entry:
                raise ValueError("Inconsistent supplier lead-time source rows")
    residuals={s:[] for s in expected}
    forecast_hash=None
    if request.demand_variability=="forecast_error":
        meta=json.loads((results/"evaluation_manifest.json").read_text())
        forecast_hash=sha256((results/"actual_vs_predicted.csv").read_bytes()).hexdigest()
        if (meta["dataset_manifest_sha256"]!=digest or
                meta["files"]["actual_vs_predicted.csv"]!=forecast_hash):
            raise ValueError("Forecast residual provenance mismatch")
        seen=set()
        for row in records(results/"actual_vs_predicted.csv"):
            if (row["target"]==("raw_consumption" if kind=="raw" else "finished_demand")
                    and row["model"]==request.forecast_model and row["horizon_weeks"]=="1"
                    and earliest<=date.fromisoformat(row["forecast_origin"])
                    and date.fromisoformat(row["target_through"])<request.planning_date):
                key=(row["sku"],row["forecast_origin"])
                if key in seen:raise ValueError("Duplicate forecast residual observation")
                if (row["uom"] != catalog[row["sku"]]["stock_uom"] or
                        row["train_through"] >= row["forecast_origin"]):
                    raise ValueError("Forecast residual unit or training cutoff mismatch")
                seen.add(key)
                residuals[row["sku"]].append(D(row["actual"])-D(row["forecast"]))
    observations=[]
    for item in stock:
        if item.kind!=kind:continue
        pairs=sorted(history[item.sku])
        supplier=item.supplier
        observations.append(Observation(
            item=item,name=catalog[item.sku]["name"],demand=[v for _,v in pairs],
            demand_dates=[d for d,_ in pairs],lead_days=[v for s,v in leads.values() if s==supplier],
            quoted_lead_days=D(suppliers[supplier]["quoted_lead_days"]) if supplier else None,
            unit_cost=D(catalog[item.sku]["valuation_rate_usd"]) if catalog[item.sku]["valuation_rate_usd"] else None,
            forecast_errors=residuals[item.sku],supplies=[s for s in supplies if s.sku==item.sku]))
    source=dict(classification="SYNTHETIC",dataset=manifest["dataset_id"],dataset_hash=digest,
                as_of=str(request.planning_date-timedelta(days=1)),target=request.cohort,
                inventory_basis="Existing MRP movement replay and outstanding PO netting before cutoff",
                cost_basis="Single-source synthetic opening valuation reference, USD; valuation proxies",
                forecast_hash=forecast_hash,snapshot_id=None,extraction_timestamp=None)
    assumptions=[
        "Only complete weeks before cutoff are observed. Annual value annualizes their mean; no future observations.",
        "Raw target is manufacturing withdrawals; finished target is booked SO demand. Cohorts are classified independently.",
        "No reservation/cancellation fields in source: allocations are explicit external scenario inputs.",
        "Inventory position includes future non-overdue firm supply. Critical risk uses its exact dated arrival before daily mean demand.",
        "Suggested lot-for-lot quantity equals target minus total inventory position. Late existing supply may require expediting instead of another purchase.",
        "Safety stock uses lead period, while target uses lead plus review period. It does not guarantee the configured cycle service level.",
        "Normal independent-demand/lead assumptions are approximate for intermittent demand and disruption tails.",
        "Nominal unit costs support ABC and value exposure proxies; financial losses and actual turnover are unavailable.",
        "No MRP policy injection or business writes occur.",
    ]
    return observations,source,assumptions
