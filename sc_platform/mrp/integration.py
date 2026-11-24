"""Compose the existing inventory policy and MRP engines without duplicating formulas."""

from collections import defaultdict
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
import json

from pydantic import Field

from ..inventory_optimization.contracts import Request as PolicyRequest
from ..inventory_optimization.engine import calculate as calculate_policy
from ..inventory_optimization.inputs import prepare as prepare_policy
from .contracts import Request
from .engine import calculate
from .inputs import prepare

D = Decimal
ZERO = D(0)


class IntegratedRequest(Request):
    policy: PolicyRequest | None = Field(default=None)


def resolve_policy(item, rows, source_error=None):
    status = dict(sku=item.sku, warehouse=item.warehouse, uom=item.uom,
                  available=False, reason=source_error, values=None, effective_lead_days=None)
    if source_error:
        return status
    matches = [r for r in rows if r["sku"] == item.sku]
    if len(matches) != 1:
        status["reason"] = "Policy identity is missing or duplicated"
        return status
    row = matches[0]
    status["values"] = row
    if row["uom"] != item.uom or row["warehouse"] != item.warehouse:
        status["reason"] = "Policy warehouse or stock UOM does not match MRP"
        return status
    if D(str(row["on_hand"])) != item.on_hand or D(str(row["allocated"])) != item.allocated:
        status["reason"] = "Policy inventory state does not match MRP"
        return status
    if row["status"] == "INSUFFICIENT DATA" or row["safety_stock"] is None or row["lead_days"] is None:
        status["reason"] = "; ".join(row.get("notes", [])) or "Insufficient safety-stock or lead-time evidence"
        return status
    floor = D(str(row["safety_stock"]))
    lead = D(str(row["lead_days"]))
    if not floor.is_finite() or floor < 0 or not lead.is_finite() or lead < 0:
        status["reason"] = "Policy returned an invalid safety stock or lead time"
        return status
    status.update(available=True, reason=None,
                  effective_lead_days=int(lead.to_integral_value(rounding=ROUND_CEILING)))
    return status


def compare(request, items, boms, lines, demands, supplies, firm, policy_rows, source_error=None):
    """Pure integration and comparison; policy rows are authoritative engine outputs."""
    if any(i.kind == "raw" and i.safety_stock != ZERO for i in items):
        raise ValueError("Integrated preview requires policy-derived raw floors; clear manual raw safety stock")
    baseline = calculate(request, items, boms, lines, demands, supplies, firm)
    relevant = {r["sku"] for r in baseline["materials"]}
    policies = [resolve_policy(i, policy_rows, source_error) for i in items if i.sku in relevant]
    by_sku = {p["sku"]: p for p in policies}
    adjusted = []
    for item in items:
        policy = by_sku.get(item.sku)
        if item.kind == "raw" and policy and policy["available"]:
            # The computed reserve is continuous; only actual purchase quantities
            # are rounded by the unchanged MRP engine to stock-unit increments.
            adjusted.append(item.model_copy(update={
                "safety_stock": D(str(policy["values"]["safety_stock"])),
                "lead_days": policy["effective_lead_days"],
                "lead_samples": policy["values"]["lead_samples"],
                "lead_basis": policy["values"]["lead_basis"],
            }))
        else:
            adjusted.append(item.model_copy())
    integrated = calculate(request, adjusted, boms, lines, demands, supplies, firm)
    if (baseline["demand_and_production"] != integrated["demand_and_production"] or
            baseline["pegging"] != integrated["pegging"]):
        raise ValueError("Policy integration unexpectedly changed demand, MPS or BOM requirements")
    comparisons = []
    affected, late = set(), set()
    totals = {key: defaultdict(lambda: ZERO) for key in
              ("gross_by_uom", "baseline_procurement_by_uom", "integrated_procurement_by_uom",
               "incremental_procurement_by_uom")}
    for before, after in zip(baseline["materials"], integrated["materials"], strict=True):
        if any(before[k] != after[k] for k in ("sku", "week", "uom", "gross_requirements", "scheduled_receipts")):
            raise ValueError("Policy integration changed a material identity, gross demand or confirmed receipt")
        policy = by_sku[after["sku"]]
        delta = after["planned_order_receipts"] - before["planned_order_receipts"]
        if policy["available"] and delta > ZERO:
            affected.add(after["sku"])
        if after["lead_time_shortage"]:
            late.add(after["sku"])
        if not policy["available"]:
            risk = "POLICY UNAVAILABLE · BASELINE RETAINED"
        elif after["lead_time_shortage"]:
            risk = "LATE RELEASE · ACTION REQUIRED"
        elif after["firm_only_balance"] < ZERO:
            risk = "FIRM SUPPLY SHORTAGE"
        elif after["firm_only_balance"] < after["safety_stock"]:
            risk = "RESERVE BELOW FLOOR UNTIL PURCHASE APPROVAL"
        else:
            risk = "FIRM COVERAGE"
        comparisons.append(dict(sku=after["sku"], week=after["week"], uom=after["uom"],
                                baseline=before, integrated=after,
                                additional_planned_receipt=delta,
                                policy_available=policy["available"], policy_reason=policy["reason"],
                                risk_status=risk))
        unit = after["uom"]
        totals["gross_by_uom"][unit] += after["gross_requirements"]
        totals["baseline_procurement_by_uom"][unit] += before["planned_order_receipts"]
        totals["integrated_procurement_by_uom"][unit] += after["planned_order_receipts"]
        totals["incremental_procurement_by_uom"][unit] += delta
    return dict(baseline=baseline, integrated=integrated, comparison=comparisons, policies=policies,
                integration_summary={**{key: dict(sorted(value.items())) for key, value in totals.items()},
                                     "safety_stock_related_components": len(affected),
                                     "late_release_components": len(late),
                                     "unavailable_policy_components": sum(not p["available"] for p in policies),
                                     "earliest_net_requirement": integrated["summary"]["earliest_shortage"],
                                     "earliest_firm_supply_shortage": min(
                                         (r["week"] for r in integrated["materials"] if r["firm_only_balance"] < ZERO),
                                         default=None)})


def encode(value):
    result = json.loads(json.dumps(value, default=str, sort_keys=True))
    result["calculation_id"] = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def integrated_preview(request):
    mrp_request = Request.model_validate(request.model_dump(exclude={"policy"}))
    items, boms, lines, demands, supplies, firm, source, assumptions, warnings = prepare(mrp_request)
    config = request.policy or PolicyRequest(planning_date=request.start_date)
    if "planning_date" in config.model_fields_set and config.planning_date != request.start_date:
        raise ValueError("MRP and inventory policy must use the same planning date")
    if config.cohort != "raw_consumption":
        raise ValueError("MRP integration accepts raw-material consumption policies only")
    raw_skus = {i.sku for i in items if i.kind == "raw"}
    allocated = {k: v for k,v in request.allocated_stock.items() if k in raw_skus}
    if config.allocated_stock and config.allocated_stock != allocated:
        raise ValueError("Policy and MRP allocation assumptions must agree")
    config = config.model_copy(update={"planning_date": request.start_date, "allocated_stock": allocated})
    observations, policy_source, policy_assumptions = prepare_policy(config)
    policy_assumptions = [
        "The standalone Inventory Optimization engine performs no MRP injection or business writes. This integration service applies its raw reserve floors and lead evidence to a calculation-only preview."
        if text == "No MRP policy injection or business writes occur." else text
        for text in policy_assumptions
    ]
    result = calculate_policy(config, observations)
    source_error = None
    if any(source.get(k) != policy_source.get(k) for k in ("dataset", "dataset_hash", "as_of", "classification")):
        source_error = "Policy dataset, cutoff or classification does not match MRP"
    comparison = compare(mrp_request, items, boms, lines, demands, supplies, firm, result["items"], source_error)
    shared = dict(source=source, parameters=mrp_request.model_dump(mode="json"),
                  opening_inventory=[i.model_dump(mode="json") for i in items])
    integration_assumptions = [
        "Only raw safety-stock floors and policy lead-time evidence affect MRP netting. ROP, target and suggested optimization purchases are reporting only.",
        "Unavailable or mismatched policies retain the baseline SKU result and require review; no verified zero reserve is substituted.",
        "Weekly confirmed receipts retain MRP's next-Monday availability convention. Planned purchases remain conditional recommendations.",
        "Policy lead-day means are rounded upward to whole calendar days for release offsets, consistent with MRP.",
        "Per-week procurement differences are signed timing changes; horizon totals measure the incremental reserve requirement.",
    ]
    baseline = comparison["baseline"]
    baseline.update(shared, assumptions=assumptions,
                    warnings=sorted(set(baseline["warnings"] + warnings)))
    comparison["baseline"] = encode(baseline)
    integrated = comparison["integrated"]
    integrated.update(shared, assumptions=assumptions + integration_assumptions,
                      warnings=sorted(set(integrated["warnings"] + warnings + [
                          p["sku"]+": "+p["reason"] for p in comparison["policies"] if not p["available"]])))
    applied = {p["sku"]: p for p in comparison["policies"] if p["available"]}
    integrated["opening_inventory"] = []
    for item in items:
        metadata = item.model_dump(mode="json")
        if item.sku in applied:
            policy = applied[item.sku]
            metadata.update(safety_stock=str(policy["values"]["safety_stock"]),
                            lead_days=policy["effective_lead_days"],
                            lead_samples=policy["values"]["lead_samples"],
                            lead_basis=policy["values"]["lead_basis"])
        integrated["opening_inventory"].append(metadata)
    comparison["integrated"] = encode(integrated)
    comparison.update(source=source, policy_source=policy_source,
                      policy_parameters=config.model_dump(mode="json"),
                      policy_assumptions=policy_assumptions,
                      parameters=request.model_dump(mode="json"))
    return encode(comparison)
