"""Pure inventory policy math, date-aware exposure and cohort classification."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, localcontext, ROUND_CEILING

from ..mrp.engine import rounded

D = Decimal
ZERO = D(0)
Z_VALUES = {D(".90"): D("1.282"), D(".95"): D("1.645"), D(".975"): D("1.960"), D(".99"): D("2.326")}
MIN_DEMAND = 8
MIN_LEADS = 5


def mean(values):
    return sum(values, ZERO) / len(values) if values else None


def deviation(values):
    if len(values) < 2:
        return None
    average = mean(values)
    return (sum(((v - average) ** 2 for v in values), ZERO) / (len(values) - 1)).sqrt()


def policy_levels(average, uncertainty, lead_weeks, lead_std, z, review_weeks):
    safety = z * (lead_weeks * uncertainty**2 + average**2 * lead_std**2).sqrt()
    reorder = average * lead_weeks + safety
    target = average * (lead_weeks + review_weeks) + safety
    return safety, reorder, target


def dated_risk(start, available, daily_demand, supplies, days):
    arrivals = defaultdict(lambda: ZERO)
    for supply in supplies:
        if supply.due >= start:
            arrivals[supply.due] += supply.ordered - supply.received - supply.cancelled
    balance = available
    first = None
    max_shortage = ZERO
    weekly = []
    for offset in range(days):
        stamp = start + timedelta(days=offset)
        balance += arrivals[stamp]
        balance -= daily_demand
        if balance < 0:
            first = first or stamp
            max_shortage = max(max_shortage, -balance)
        if (offset + 1) % 7 == 0 or offset == days-1:
            weekly.append(dict(date=stamp, firm_balance=balance))
    return first, max_shortage, weekly


def analyze_one(request, obs):
    item = obs.item
    start = request.planning_date
    if any(d >= start or d.weekday() != 0 for d in obs.demand_dates):
        raise ValueError("Demand includes future or non-weekly observations")
    if any(b - a != timedelta(weeks=1) for a,b in zip(obs.demand_dates, obs.demand_dates[1:])):
        raise ValueError("Demand history contains an unobserved week")
    if obs.demand_dates and obs.demand_dates[-1] != start - timedelta(weeks=1):
        raise ValueError("Demand history does not end at the planning cutoff")
    weekly_mean, historical_std = mean(obs.demand), deviation(obs.demand)
    available = item.on_hand - item.allocated
    incoming = overdue = ZERO
    eligible = []
    for supply in obs.supplies:
        qty = supply.ordered - supply.received - supply.cancelled
        if supply.due < start:
            overdue += qty
        else:
            incoming += qty
            eligible.append(supply)
    position = available + incoming
    notes = []
    leads = obs.lead_days
    lead_mean = mean(leads) if leads else obs.quoted_lead_days
    lead_basis = ("Completed PO final lead days before cutoff" if leads else
                  "Declared supplier quote" if lead_mean is not None else
                  "Unavailable: no supplier or manufacturing lead time")
    if item.sku in request.lead_time_override_days:
        lead_mean = request.lead_time_override_days[item.sku]
        leads = []
        lead_basis = "Explicit constant lead-time scenario"
    if not leads and lead_mean is not None:
        notes.append("Lead variability unavailable; constant declared/scenario lead used")
    lead_weeks = lead_mean / 7 if lead_mean is not None else None
    lead_std = deviation([x/7 for x in leads])
    sigma = historical_std
    variability = "Historical weekly target sample standard deviation"
    if request.demand_variability == "forecast_error":
        if len(obs.forecast_errors) >= MIN_DEMAND:
            sigma = deviation(obs.forecast_errors)
            variability = "Historical one-week forecast residual sample standard deviation"
        else:
            notes.append("Fewer than eight visible forecast residuals; historical demand variability used")
    use_combined = request.lead_variability != "demand_only" and len(leads) >= MIN_LEADS
    if request.lead_variability != "demand_only" and not use_combined:
        notes.append("Fewer than five completed PO leads; demand-only safety stock formula used")
    lead_sigma = lead_std if use_combined else ZERO
    coverage = available / weekly_mean if weekly_mean is not None and weekly_mean > 0 else None
    increment = D(1) if item.uom == "Nos" else D(".001")
    near_zero = weekly_mean is not None and 0 < weekly_mean < increment / 2
    cv = historical_std / weekly_mean if historical_std is not None and weekly_mean and not near_zero else None
    enough = len(obs.demand) >= MIN_DEMAND
    xyz = None
    if enough and cv is not None:
        xyz = "X" if cv <= request.xyz_x else "Y" if cv <= request.xyz_y else "Z"
    zeros = sum(x == 0 for x in obs.demand)
    intermittent = enough and 0 < zeros < len(obs.demand)
    cost_ok = obs.unit_cost is not None and obs.unit_cost > 0
    if not cost_ok:
        notes.append("Missing or zero cost: ABC and monetary exposure unavailable")
    if enough and weekly_mean == 0:
        notes.append("Zero mean demand: CV, XYZ and positive-consumption ABC classification unavailable")
    annual_value = weekly_mean * 52 * obs.unit_cost if enough and cost_ok else None
    value = item.on_hand * obs.unit_cost if cost_ok else None
    row = dict(sku=item.sku, name=obs.name, uom=item.uom, warehouse=item.warehouse, supplier=item.supplier,
               on_hand=item.on_hand, allocated=item.allocated, available=available,
               confirmed_incoming=incoming, overdue_incoming=overdue, inventory_position=position,
               demand_samples=len(obs.demand), average_weekly_demand=weekly_mean,
               demand_standard_deviation=historical_std, uncertainty_standard_deviation=sigma,
               variability_basis=variability, lead_days=lead_mean, lead_weeks=lead_weeks,
               lead_standard_deviation_weeks=lead_std, lead_samples=len(leads), lead_basis=lead_basis,
               service_level=request.service_level, z=Z_VALUES[request.service_level],
               method="Demand and lead-time variability" if use_combined else "Demand variability only",
               coverage_weeks=coverage, cv=cv, xyz=xyz, abc=None, annual_consumption_value=annual_value,
               annual_value_basis="Mean visible weekly target × 52 × synthetic opening unit value",
               unit_cost=obs.unit_cost, cost_basis=obs.cost_basis, inventory_value_proxy=value,
               intermittent=intermittent, zero_demand_weeks=zeros,
               slow_moving=enough and sum(obs.demand[-8:],ZERO)==0 and item.on_hand>0,
               safety_stock=None, reorder_point=None, target_stock=None, suggested_qty=None,
               difference_from_reorder=None, below_reorder=False, first_shortage_date=None,
               expected_shortage_qty=None, shortage_value_proxy=None, excess_qty=None,
               within_protection_incoming=None, weekly_projection=[], notes=notes,
               status="INSUFFICIENT DATA", risks=[], demand_history=[
                   dict(week=d,qty=q) for d,q in zip(obs.demand_dates,obs.demand)],
               incoming_supply=[dict(id=s.id,due=s.due,outstanding=s.ordered-s.received-s.cancelled)
                                for s in obs.supplies])
    if not enough or sigma is None or lead_weeks is None or near_zero:
        notes.append("Policy unavailable: need eight complete weeks, usable mean and a known lead-time basis")
        return row
    safety, reorder, target = policy_levels(weekly_mean, sigma, lead_weeks, lead_sigma,
                                           row["z"], D(request.review_weeks))
    qty = max(ZERO, target - position)
    if qty and obs.moq:
        qty = max(qty, obs.moq)
    if qty and obs.order_multiple:
        qty = (qty / obs.order_multiple).to_integral_value(rounding=ROUND_CEILING) * obs.order_multiple
    qty = rounded(qty,item.uom)
    days = max(1,int((lead_mean+D(7*request.review_weeks)).to_integral_value(rounding=ROUND_CEILING)))
    first, shortage, projection = dated_risk(start,available,weekly_mean/7,eligible,days)
    excess = max(ZERO,position-target)
    below = position <= reorder and weekly_mean > 0
    status = "HEALTHY"
    if first:
        status="CRITICAL"
    elif below:
        status="BELOW REORDER POINT"
    elif position > target*request.excess_multiplier:
        status="EXCESS"
    row.update(safety_stock=safety,reorder_point=reorder,target_stock=target,suggested_qty=qty,
               difference_from_reorder=position-reorder,below_reorder=below,status=status,
               first_shortage_date=first,expected_shortage_qty=shortage,
               shortage_value_proxy=shortage*obs.unit_cost if cost_ok else None,excess_qty=excess,
               within_protection_incoming=sum((s.ordered-s.received-s.cancelled for s in eligible
                                              if s.due<start+timedelta(days=days)),ZERO),
               weekly_projection=projection)
    if first: row["risks"].append("Mean-demand projection becomes negative before or within the protection period")
    if intermittent: row["risks"].append("Intermittent demand; normal safety-stock assumptions may misstate service")
    if lead_sigma and lead_sigma>0: row["risks"].append("Supplier lead-time variability contributes to the safety buffer")
    if overdue: row["risks"].append("Overdue supply excluded until a revised ETA is provided")
    if row["slow_moving"]: row["risks"].append("No observed target demand in the last eight weeks with physical stock")
    if cv is not None and cv>request.xyz_y: row["risks"].append("High historical demand variability")
    if obs.constraint_source: notes.append("Purchasing constraints: "+obs.constraint_source)
    return row


def classify_abc(rows, a, b):
    eligible=sorted((r for r in rows if r["annual_consumption_value"] is not None and r["annual_consumption_value"]>0),
                    key=lambda r:(-r["annual_consumption_value"],r["sku"]))
    total=sum((r["annual_consumption_value"] for r in eligible),ZERO)
    cumulative=ZERO
    for row in eligible:
        # Boundary-crossing SKU belongs to the class occupied before it is added.
        fraction=cumulative/total
        row["abc"]="A" if fraction<a else "B" if fraction<b else "C"
        cumulative+=row["annual_consumption_value"]
        row["cumulative_value_share"]=cumulative/total
        if row["abc"]=="A": row["risks"].append("High annual consumption value within the selected target cohort")
    return total


def calculate(request, observations):
    if len({o.item.sku for o in observations})!=len(observations):
        raise ValueError("Duplicate inventory SKU")
    universe={o.item.sku for o in observations}
    if any(s not in universe for s in request.selected_skus):
        raise ValueError("Unknown SKU for this demand cohort")
    with localcontext() as context:
        context.prec=38
        rows=[analyze_one(request,o) for o in sorted(observations,key=lambda o:o.item.sku)]
        annual_total=classify_abc(rows,request.abc_a,request.abc_b)
        rows=[r for r in rows if not request.selected_skus or r["sku"] in request.selected_skus]
        quantities=defaultdict(lambda:ZERO)
        for r in rows:
            if r["suggested_qty"] is not None: quantities[r["uom"]]+=r["suggested_qty"]
        coverage=[r["coverage_weeks"] for r in rows if r["coverage_weeks"] is not None]
        values=[r["inventory_value_proxy"] for r in rows]
        matrix={a+x:sum(r["abc"]==a and r["xyz"]==x for r in rows) for a in "ABC" for x in "XYZ"}
        summary=dict(sku_count=len(rows),below_reorder_count=sum(r["below_reorder"] for r in rows),
                     critical_count=sum(r["status"]=="CRITICAL" for r in rows),
                     excess_count=sum(r["status"]=="EXCESS" for r in rows),
                     insufficient_count=sum(r["status"]=="INSUFFICIENT DATA" for r in rows),
                     average_coverage_weeks=mean(coverage),coverage_eligible_count=len(coverage),
                     inventory_value_proxy=sum(values,ZERO) if all(v is not None for v in values) else None,
                     known_inventory_value_subtotal=sum((v for v in values if v is not None),ZERO),
                     unvalued_skus=sum(v is None for v in values),suggested_by_uom=dict(sorted(quantities.items())),
                     abc_unclassified=sum(r["abc"] is None for r in rows),
                     xyz_unclassified=sum(r["xyz"] is None for r in rows))
        return dict(items=rows,summary=summary,matrix=matrix,abc_cohort_annual_value=annual_total,
                    abc_cohort_size=len(observations),
                    recommendations=[r for r in rows if (r["suggested_qty"] or ZERO)>0 or r["status"]=="CRITICAL"],
                    turnover=dict(status="UNAVAILABLE",value=None,
                                  reason="No authoritative costed COGS and average inventory valuation series in this input contract"))
