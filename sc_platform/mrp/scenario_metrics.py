"""Explain calculated MRP results; no forecasting or inventory-policy formulas."""
from collections import defaultdict
from decimal import Decimal

D = Decimal
ZERO = D(0)


def procurement_attribution(before, after):
    """Pair additions/reductions within SKU only; matched quantity is timing, not new volume."""
    old = {(r['sku'], r['week']): r for r in before}
    new = {(r['sku'], r['week']): r for r in after}
    if old.keys() != new.keys():
        raise ValueError('Attribution requires identical SKU/week coverage')
    details, groups = [], {}
    for key in sorted(new):
        a, b = old[key], new[key]
        if a['uom'] != b['uom'] or a['warehouse'] != b['warehouse']:
            raise ValueError('Attribution stock identities differ')
        delta = b['planned_order_receipts'] - a['planned_order_receipts']
        drivers = []
        if a['gross_requirements'] != b['gross_requirements']:
            drivers.append('Gross material requirements changed under demand stress')
        if a['scheduled_receipts'] != b['scheduled_receipts']:
            drivers.append('Confirmed receipt availability shifted under delivery delay')
        if a['safety_stock'] != b['safety_stock']:
            drivers.append('Minimum reserve floor changed; existing UOM rounding applies')
        if delta < ZERO:
            drivers.append('Receipt reduction; paired additions elsewhere may be timing reallocation')
        if b['shortage'] > ZERO:
            drivers.append('Stock and scheduled supply before this recommendation do not cover gross requirements')
        if a['planned_order_release_date'] != b['planned_order_release_date']:
            drivers.append('Release timing changed; this does not itself add receipt quantity')
        details.append(dict(sku=key[0], week=key[1], uom=b['uom'], baseline=a, scenario=b,
                            incremental_procurement=delta, drivers=drivers or ['No changed quantity driver']))
        group = groups.setdefault(key[0], dict(sku=key[0], uom=b['uom'],
                                               gross_additions=ZERO, gross_reductions=ZERO))
        group['gross_additions'] += max(ZERO, delta)
        group['gross_reductions'] += max(ZERO, -delta)
    totals = defaultdict(lambda: dict(gross_additions=ZERO, gross_reductions=ZERO,
                                     net_increment=ZERO, timing_reallocation=ZERO))
    for group in groups.values():
        group['net_increment'] = group['gross_additions'] - group['gross_reductions']
        group['timing_reallocation'] = min(group['gross_additions'], group['gross_reductions'])
        for metric in totals[group['uom']]:
            totals[group['uom']][metric] += group[metric]
    return dict(weekly=details, by_sku=list(groups.values()), by_uom=dict(sorted(totals.items())))


def lead_risks(context, plan, policies):
    matched = {p['sku']: p for p in policies}
    risks = []
    for row in plan['recommendations']:
        policy = matched[row['sku']]
        required = min([r.get('required_date', r['week']) for r in plan['pegging']
                        if r['sku'] == row['sku'] and r['week'] == row['week']] or [row['week']])
        release = row['planned_order_release_date']
        overdue = max(0, (context.start_date-release).days)
        buffer = (release-context.start_date).days
        enough = (policy['available'] and policy['values']['lead_days'] is not None and
                  (policy['values']['lead_samples'] >= 5 or
                   'scenario' in policy['values']['lead_basis'].lower()))
        if not enough:
            level, reason = 'INSUFFICIENT DATA', 'Need five completed supplier leads or an explicit supported lead scenario'
        elif row['firm_only_balance'] < ZERO and row['earliest_feasible_receipt'] > required:
            level, reason = 'CRITICAL', 'Firm supply cannot cover demand; a normal new order placed at cutoff cannot arrive by the required date'
        elif overdue or row['earliest_feasible_receipt'] > required:
            level, reason = 'HIGH', 'Release has passed or insufficient normal lead time remains to protect the reserve'
        elif buffer <= context.approaching_release_days:
            level, reason = 'MEDIUM', 'Release falls within the selected approaching-release window'
        else:
            level, reason = 'LOW', 'Normal lead-time buffer remains; purchase still requires approval'
        risks.append(dict(sku=row['sku'], warehouse=row['warehouse'], uom=row['uom'],
                          supplier=row['supplier'], quantity=row['planned_order_receipts'],
                          required_material_date=required, planned_receipt_date=row['week'],
                          average_lead_days=policy['values']['lead_days'] if policy['values'] else None,
                          lead_samples=policy['values']['lead_samples'] if policy['values'] else 0,
                          effective_lead_days=row['lead_days'], planned_release_date=release,
                          planning_as_of_date=context.as_of_date, decision_date=context.start_date,
                          overdue_days=overdue, release_buffer_days=buffer,
                          earliest_feasible_new_receipt=row['earliest_feasible_receipt'],
                          firm_only_balance=row['firm_only_balance'], classification=level, reason=reason,
                          confirmed=False))
    return risks


def summarize(plan, risks, attribution):
    materials = plan['integrated']['materials']
    final = {}
    for row in materials:
        final[row['sku']] = row
    inventory = defaultdict(lambda: ZERO)
    for row in final.values():
        inventory[row['uom']] += row['projected_balance']
    firm = [r for r in materials if r['firm_only_balance'] < ZERO]
    return dict(**plan['integration_summary'],
                planned_production=plan['integrated']['summary']['planned_production'],
                shortage_components=len({r['sku'] for r in firm}),
                shortage_periods=len(firm),
                reserve_net_requirement_periods=plan['integrated']['summary']['shortage_buckets'],
                critical_components=len({r['sku'] for r in risks if r['classification']=='CRITICAL'}),
                overdue_order_releases=sum(r['overdue_days'] > 0 for r in risks),
                risk_counts={level: sum(r['classification']==level for r in risks)
                             for level in ['CRITICAL','HIGH','MEDIUM','LOW','INSUFFICIENT DATA']},
                earliest_projected_shortage=min((r['week'] for r in firm), default=None),
                ending_projected_inventory_by_uom=dict(sorted(inventory.items())),
                procurement_attribution_by_uom=attribution['by_uom'])
