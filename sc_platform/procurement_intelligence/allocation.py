"""Bounded indicative sourcing heuristics; never create purchase orders."""
from datetime import timedelta
from decimal import Decimal,ROUND_CEILING,ROUND_FLOOR

D=Decimal
STRATEGIES=['lowest_price','shortest_lead','highest_reliability','balanced','diversified']


def allocation_preview(recommendation,candidates,start,rules,currency=None):
    qty=D(str(recommendation['planned_order_receipts']));sku=recommendation['sku'];uom=recommendation['uom']
    step=D(1) if uom=='Nos' else D('.001')
    required=recommendation.get('required_material_date',recommendation['week'])
    if not qty.is_finite() or qty<0 or qty%step:raise ValueError('Required quantity must be finite, nonnegative and native-UOM consistent')
    if len({c.supplier for c in candidates})!=len(candidates):raise ValueError('Duplicate supplier candidate')
    eligible=[];excluded=[]
    currencies={c.currency for c in candidates if c.relationship_evidence and c.sku==sku and c.uom==uom and c.approved is not False and c.active is not False}
    selected=currency or (next(iter(currencies)) if len(currencies)==1 else None)
    bases={c.price_basis for c in candidates if c.currency==selected and c.sku==sku and c.uom==uom and c.relationship_evidence and c.approved is not False and c.active is not False}
    for c in candidates:
        reason=None
        if not c.relationship_evidence:reason='No verified material relationship'
        elif c.sku!=sku or c.uom!=uom:reason='SKU or stock UOM mismatch'
        elif c.approved is False or c.active is False:reason='Known unapproved or inactive supplier'
        elif not selected or c.currency!=selected:reason='Incompatible currency; no verified FX conversion'
        elif len(bases)>1:reason='Incompatible purchase price bases'
        elif c.lead_days is None or c.lead_samples<rules.minimum_samples:reason='Insufficient actual lead-time evidence'
        elif start+timedelta(days=int(c.lead_days.to_integral_value(rounding=ROUND_CEILING)))>required:
            reason='Normal new order cannot arrive by unchanged required material date'
        if reason:excluded.append(dict(supplier=c.supplier,reason=reason))
        else:eligible.append(c)
    reference=next((c for c in candidates if c.supplier==recommendation.get('supplier') and c.sku==sku and c.uom==uom and c.currency==selected),None)
    baseline_cost=qty*reference.price if reference and reference.price is not None else None
    plans=[]
    for strategy in STRATEGIES:
        candidates_for=list(eligible)
        if strategy=='lowest_price':candidates_for=[c for c in candidates_for if c.price is not None]
        if strategy=='highest_reliability':candidates_for=[c for c in candidates_for if c.otd is not None and c.otd_samples>=rules.minimum_samples]
        if strategy=='balanced':candidates_for=[c for c in candidates_for if c.composite is not None]
        key={'lowest_price':lambda c:c.price,'shortest_lead':lambda c:c.lead_days,
             'highest_reliability':lambda c:-c.otd,'balanced':lambda c:-c.composite,
             'diversified':lambda c:c.supplier}[strategy]
        candidates_for=sorted(candidates_for,key=lambda c:(key(c),c.supplier))
        reason=None
        if not candidates_for:reason='No eligible on-time candidates with this strategy evidence'
        elif strategy=='diversified' and len(candidates_for)<2:reason='Only one evidenced source; diversification unavailable'
        elif strategy=='diversified' and qty and qty<step*len(candidates_for):reason='Required quantity cannot diversify across native stock-unit increments'
        elif strategy=='diversified' and any(any(v is not None for v in [c.moq,c.multiple,c.capacity]) for c in candidates_for):
            reason='Constrained diversification not implemented; no unsupported capacity-feasible claim'
        remaining=qty;allocations=[]
        if not reason and qty:
            for index,c in enumerate(candidates_for):
                take=remaining
                if strategy=='diversified':take=(remaining/D(len(candidates_for)-index)/step).to_integral_value(rounding=ROUND_FLOOR)*step
                if c.capacity is not None:take=min(take,c.capacity)
                multiple=c.multiple or step
                take=(take/multiple).to_integral_value(rounding=ROUND_FLOOR)*multiple
                if c.moq is not None and take<c.moq:continue
                if take<=0:continue
                days=int(c.lead_days.to_integral_value(rounding=ROUND_CEILING))
                allocations.append(dict(supplier=c.supplier,qty=take,uom=uom,currency=selected,
                                        historical_unit_price=c.price,estimated_purchase_cost=take*c.price if c.price is not None else None,
                                        earliest_indicative_receipt=start+timedelta(days=days),
                                        required_receipt_date=required,supplier_release_date=required-timedelta(days=days),
                                        mrp_lead_discrepancy_days=days-recommendation['lead_days'],
                                        relationship_evidence=c.relationship_evidence,confirmed=False,
                                        moq=c.moq,multiple=c.multiple,capacity=c.capacity,
                                        missing_constraints=[name for name in ['moq','multiple','capacity','approved','active'] if getattr(c,name) is None]))
                remaining-=take
                if remaining==0:break
        allocated=qty-remaining
        costs=[r['estimated_purchase_cost'] for r in allocations]
        total=sum(costs,D(0)) if costs and all(v is not None for v in costs) else None
        ties=[c.supplier for c in candidates_for if key(c)==key(candidates_for[0])] if candidates_for else []
        plans.append(dict(strategy=strategy,status='UNVERIFIED' if allocations else 'UNAVAILABLE' if qty else 'EMPTY',
                          allocation_kind='Indicative heuristic; not globally optimal or operationally validated',
                          reason=reason,allocations=allocations,required_qty=qty,allocated_qty=allocated,unallocated_qty=remaining,
                          currency=selected,estimated_purchase_cost=total,
                          cost_label='Estimated Purchase Cost Based on Available Transaction Prices',
                          weighted_average_unit_cost=total/allocated if total is not None and allocated else None,
                          baseline_historical_cost=baseline_cost,
                          estimated_scenario_saving=baseline_cost-total if baseline_cost is not None and total is not None and remaining==0 else None,
                          realized_saving=None,landed_cost=None,
                          largest_supplier_share=max((r['qty']/allocated for r in allocations),default=None),
                          tied_best_candidates=ties,tie_break='Supplier ID for deterministic heuristic order; not a unique-best claim',
                          unsupported=['Current quotations','Current approval/availability','Unprovided MOQ, multiples or dated capacity','Landed costs','Supplier delivery commitment'],
                          delivery_risk='Normal lead-date check passed for allocated rows; averages are not delivery guarantees' if allocations else 'Required timing/evidence cannot be validated'))
    return dict(recommendation=recommendation,currency=selected,excluded_candidates=excluded,plans=plans,
                source_kind='MRP recommendation; not a confirmed PO',confirmed=False)
