"""In-memory scenario orchestration over the existing, unchanged planning engines."""
from datetime import date, timedelta
from decimal import Decimal

from ..inventory_optimization.contracts import Request as PolicyRequest
from ..inventory_optimization.engine import calculate as calculate_policy
from ..inventory_optimization.inputs import prepare as prepare_policy
from .contracts import Request
from .inputs import prepare, records, RESULTS
from .integration import compare, encode
from .scenario_contracts import Scenario
from .scenario_metrics import procurement_attribution, lead_risks, summarize

D = Decimal


def stress_demands(demands, multiplier, demand_policy):
    """Stress only the unconsumed forecast. Bookings, fulfillment and backlog stay factual."""
    adjusted, evidence = [], []
    for row in demands:
        booked = row.confirmed - row.cancelled
        unconsumed = max(D(0), row.forecast-booked) if demand_policy=='consume_forecast' else D(0)
        forecast = row.forecast + (multiplier-D(1))*unconsumed
        adjusted.append(row.model_copy(update={'forecast': forecast}))
        evidence.append(dict(**row.model_dump(), original_forecast=row.forecast,
                             stressed_forecast=forecast, unconsumed_forecast=unconsumed,
                             stress_increment=forecast-row.forecast))
    return adjusted, evidence


def delay_supplies(supplies, items, start, scenario):
    catalog = {i.sku: i for i in items}
    raw = {i.sku for i in items if i.kind=='raw'}
    suppliers = {i.supplier for i in items if i.supplier}
    if any(s not in raw for s in scenario.components):
        raise ValueError('Delay component must be an exact raw-material SKU')
    if any(s not in suppliers for s in scenario.suppliers):
        raise ValueError('Unknown synthetic supplier for delay scenario')
    adjusted, evidence = [], []
    for supply in supplies:
        item = catalog[supply.sku]
        selected = (supply.sku in raw and
                    (not scenario.suppliers or item.supplier in scenario.suppliers) and
                    (not scenario.components or supply.sku in scenario.components))
        # Never revive an already overdue PO with a guessed revised ETA.
        applied = scenario.delay_days if selected and supply.due >= start else 0
        changed = supply.model_copy(update={'due': supply.due+timedelta(days=applied)})
        adjusted.append(changed)
        evidence.append(dict(id=supply.id, sku=supply.sku, supplier=item.supplier,
                             source_kind='CONFIRMED PURCHASE ORDER' if supply.sku in raw else 'EXISTING WORK ORDER',
                             original_due=supply.due, scenario_due=changed.due,
                             outstanding=supply.ordered-supply.received-supply.cancelled,
                             delay_applied_days=applied, original_overdue=supply.due < start,
                             affected=bool(applied), source_quantity_confirmed=True,
                             scenario_due_is_assumption=bool(applied)))
    return adjusted, evidence


def forecast_audit(request, source):
    if request.demand_policy=='orders_only':
        return dict(status='NOT USED', training_cutoff=None, availability='Confirmed orders only', rows=0)
    selected = set(request.finished_products)
    rows = [r for r in records(RESULTS/'actual_vs_predicted.csv')
            if r['target']=='finished_demand' and r['model']==request.forecast_model and
            r['forecast_origin']==str(request.start_date) and
            int(r['horizon_weeks'])==request.horizon_weeks and (not selected or r['sku'] in selected)]
    if not rows or len({r['sku'] for r in rows}) != len(rows):
        raise ValueError('Forecast origin has missing or duplicate SKU coverage')
    if any(date.fromisoformat(r['train_through']) >= request.start_date for r in rows):
        raise ValueError('Forecast training is not strictly before scenario start')
    return dict(status='RETROSPECTIVE RECONSTRUCTION', rows=len(rows),
                forecast_origin=request.start_date,
                training_cutoff=max(date.fromisoformat(r['train_through']) for r in rows),
                target_through=max(date.fromisoformat(r['target_through']) for r in rows),
                forecast_hash=source['forecast_hash'], generated_at=None,
                availability='Artifact has no publication timestamp: historical point-in-time availability is unverified. Only causal training prefixes are verified; future actual columns are not used.')


def analyze(request):
    context = request.context
    if context.mode != 'historical':
        raise ValueError('Operational scenarios unavailable: this adapter supplies frozen SYNTHETIC history, not current ERPNext demand/stock/forecast facts. Select historical explicitly; no old date is substituted.')
    mrp = Request.model_validate({k: v for k,v in context.model_dump().items() if k in Request.model_fields})
    items, boms, lines, demands, supplies, firm, source, assumptions, warnings = prepare(mrp)
    forecast = forecast_audit(mrp, source)
    raw = {i.sku for i in items if i.kind=='raw'}
    config = PolicyRequest(planning_date=context.start_date, lookback_weeks=context.lookback_weeks,
                           service_level=context.service_level, demand_variability=context.demand_variability,
                           lead_variability=context.lead_variability, forecast_model=context.forecast_model,
                           allocated_stock={k:v for k,v in context.allocated_stock.items() if k in raw})
    observations, policy_source, policy_assumptions = prepare_policy(config)
    if any(source[k] != policy_source[k] for k in ['dataset','dataset_hash','classification','as_of']):
        raise ValueError('Scenario engines do not share the same source and as-of date')
    planning = dict(**context.model_dump(), classification='HISTORICAL / SYNTHETIC',
                    weekly_buckets='Monday dates, 7 calendar days; confirmed MRP receipts usable next Monday',
                    policy_risk_buckets='Independent daily historical-mean projection; not the MRP gross-requirement risk measure',
                    timezone='Date-only source calendar; no intraday timezone conversion',
                    forecast_data_cutoff=forecast['training_cutoff'], forecast_availability=forecast['status'],
                    supplier_lead_assumption='Visible completed supplier PO final-receipt leads; policy fallback and sample size retained')
    assumptions = assumptions + [text for text in policy_assumptions
                                 if text != 'No MRP policy injection or business writes occur.'] + [
        'Historical/SYNTHETIC retrospective reconstruction; forecast publication time is unverified. No claim of contemporaneous forecast availability.',
        'Demand multiplier stresses only the unconsumed forecast once; confirmed bookings, delivered/cancelled quantities and overdue backlog remain unchanged.',
        'Safety-stock history and residuals remain unstressed observed facts. These policy methods depend on past variability, not the future demand multiplier.',
        'Delay applies only to selected, originally non-overdue confirmed raw PO receipts; supplier and component selectors intersect. Historical lead samples, WOs and new MRP recommendation dates are not delayed.',
        'No production rescheduling under supplier delays; material constraints and infeasible proposed receipts remain exposed. Existing overdue WO scenario is explicit.',
        'Shortage counts mean negative firm-only SKU/week balances; reserve net-requirement periods are reported separately. No realized service or stockout probability is inferred.',
        'Attribution pairs additions/reductions within each SKU only; timing reallocation is offsetting receipt volume counted once, not proof of a sole timing cause when other drivers change. Lead constraints affect feasibility, not extra gross demand.',
    ]
    results, cache = {}, {}

    def run(scenario):
        canonical = scenario.model_dump(exclude={'name'})
        canonical['suppliers'] = sorted(canonical['suppliers'])
        canonical['components'] = sorted(canonical['components'])
        key = str(canonical)
        if key in cache:
            return cache[key]
        changed_demands, demand_evidence = stress_demands(demands, scenario.demand_multiplier, mrp.demand_policy)
        changed_supplies, supply_evidence = delay_supplies(supplies, items, mrp.start_date, scenario)
        due_by_id = {s.id:s.due for s in changed_supplies}
        changed_obs = [o.model_copy(update={'supplies':[
            s.model_copy(update={'due':due_by_id[s.id]}) for s in o.supplies]}) for o in observations]
        policy = calculate_policy(config.model_copy(update={'service_level':scenario.service_level}), changed_obs)
        plan = compare(mrp, items, boms, lines, changed_demands, changed_supplies, firm, policy['items'])
        attribution = procurement_attribution(plan['baseline']['materials'], plan['integrated']['materials'])
        # Timing constraints provide context; do not assign their quantities as reserve increments.
        for row in attribution['weekly']:
            late_supply = [s for s in changed_supplies if s.sku==row['sku'] and s.due>row['week']
                           and s.due>=mrp.start_date]
            row['later_confirmed_supply_ids'] = [s.id for s in late_supply]
        risks = lead_risks(context, plan['integrated'], plan['policies'])
        value = encode(dict(scenario=canonical, planning_context=planning, source=source,
                            policy_source=policy_source, forecast=forecast,
                            baseline=plan['baseline'], integrated=plan['integrated'], policies=plan['policies'],
                            demand_evidence=demand_evidence, supply_evidence=supply_evidence,
                            attribution=attribution, lead_risks=risks,
                            summary=summarize(plan, risks, attribution), assumptions=assumptions,
                            warnings=sorted(set(warnings+plan['baseline']['warnings']+plan['integrated']['warnings']))))
        results[value['calculation_id']] = value
        cache[key] = value['calculation_id']
        return cache[key]

    base = Scenario(name='Reference', service_level=context.service_level)
    reference = run(base)
    requested = [dict(name=s.name, calculation_id=run(s)) for s in request.scenarios]
    sensitivity = {}
    specs = {
        'service_level': [Scenario(name=f'{int(s*100)}%',service_level=s) for s in [D('.90'),D('.95'),D('.99')]],
        'demand': [Scenario(name=f'Demand {s}',service_level=context.service_level,demand_multiplier=s)
                   for s in [D('.90'),D(1),D('1.10'),D('1.20')]],
        'supplier_delay': [Scenario(name=f'Delay {d} days',service_level=context.service_level,delay_days=d)
                           for d in [0,3,7,14]],
    }
    for group, variants in specs.items():
        sensitivity[group] = [dict(name=s.name,calculation_id=run(s)) for s in variants]
    # Explicit monotonicity check, holding every other assumption fixed.
    levels = [results[r['calculation_id']]['policies'] for r in sensitivity['service_level']]
    for low, high in zip(levels,levels[1:]):
        for a,b in zip(low,high,strict=True):
            if a['sku']!=b['sku']:
                raise ValueError('Service sensitivity changed component coverage')
            if a['available'] and b['available'] and D(b['values']['safety_stock']) < D(a['values']['safety_stock']):
                raise ValueError('Higher Z reduced safety stock with fixed evidence')
    reference_materials = results[reference]['integrated']['materials']
    # Cross-scenario attribution uses decoded Decimal quantities, preserving JSON precision.
    def decimal_rows(rows):
        fields = ['planned_order_receipts','gross_requirements','scheduled_receipts','safety_stock','shortage']
        return [{**r,**{k:D(r[k]) for k in fields}} for r in rows]
    for value in results.values():
        value['versus_reference'] = procurement_attribution(decimal_rows(reference_materials),
                                                           decimal_rows(value['integrated']['materials']))
        # Hash includes all evidence, including reference comparison, but identity remains
        # the pre-comparison scenario ID so references cannot become circular.
        value['comparison_hash'] = encode(value)['calculation_id']
    return encode(dict(planning_context=planning, reference=reference, requested=requested,
                       sensitivity=sensitivity, results=results, assumptions=assumptions,
                       source=source, policy_source=policy_source, forecast=forecast,
                       service_safety_monotonic=True))
