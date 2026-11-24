"""Read-only source/service composition; no persistent procurement state."""
from datetime import date
from decimal import Decimal
from ..mrp.integration import IntegratedRequest,integrated_preview,encode
from ..mrp.contracts import Request as MrpRequest
from .inputs import prepare
from .engine import price_analysis,supplier_metrics,scorecard,spend_analysis,risk
from .contracts import Candidate
from .allocation import allocation_preview

D=Decimal


def prepare_preview(request):
    context=request.context
    if context.mode!='historical':raise ValueError('Procurement operational mode unavailable: current quotes, approval and manufacturing adapter are unverified; select historical explicitly')
    facts,source=prepare(context.start_date)
    mrp_request={k:v for k,v in context.model_dump().items() if k in MrpRequest.model_fields}
    policy=dict(planning_date=context.start_date,service_level=context.service_level,lookback_weeks=context.lookback_weeks,
                forecast_model=context.forecast_model,demand_variability=context.demand_variability,lead_variability=context.lead_variability)
    plan=integrated_preview(IntegratedRequest(**mrp_request,policy=policy))
    if any(source[k]!=plan['source'][k] for k in ['dataset','dataset_hash','as_of']):raise ValueError('Procurement and MRP source/cutoff mismatch')
    prices=price_analysis(facts['prices']);suppliers=[supplier_metrics(s,facts['orders'],request.rules) for s in facts['suppliers']]
    supplier_map={s['supplier']:s for s in suppliers};material_map={m['id']:m for m in facts['materials']}
    evaluations=[]
    for relationship in facts['relationships']:
        for price in prices:
            if price['supplier']!=relationship['supplier'] or price['sku']!=relationship['sku']:continue
            metrics=supplier_map[relationship['supplier']]
            card=scorecard(price,prices,metrics,request.rules)
            evaluations.append(dict(**relationship,uom=price['uom'],currency=price['currency'],price=price,
                                    delivery=metrics,scorecard=card,risk=risk(metrics,request.rules),
                                    approval='UNAVAILABLE; historical relationship only',moq=None,capacity=None,
                                    price_risk='HIGH' if price['price_cv'] is not None and price['price_cv']>request.rules.price_cv_warning else 'INSUFFICIENT DATA' if price['price_cv'] is None else 'LOW'))
    relationships_by_sku={sku:{r['supplier'] for r in facts['relationships'] if r['sku']==sku} for sku in material_map}
    materials=[dict(sku=sku,name=m['name'],uom=m['stock_uom'],observed_suppliers=len(relationships_by_sku[sku]),
                    sourcing_exposure='HIGH · SINGLE OBSERVED SOURCE' if len(relationships_by_sku[sku])==1 else 'INSUFFICIENT DATA' if not relationships_by_sku[sku] else 'MULTIPLE HISTORICAL SOURCES') for sku,m in sorted(material_map.items())]
    for s in suppliers:s['risk']=risk(s,request.rules)
    recommendations=[]
    for row in plan['integrated']['recommendations']:
        required=min([r.get('required_date',r['week']) for r in plan['integrated']['pegging'] if r['sku']==row['sku'] and r['week']==row['week']] or [row['week']])
        recommendations.append(dict(row,id=row['sku']+'|'+row['week'],required_material_date=required,
                                    inventory_policy=next(p for p in plan['policies'] if p['sku']==row['sku']),confirmed=False))
    spend=spend_analysis(facts['prices'])
    largest={}
    for row in spend:
        if row['dimension']=='supplier' and row['share'] is not None and (row['currency'] not in largest or row['share']>largest[row['currency']]['share']):
            largest[row['currency']]=dict(supplier=row['key'],share=row['share'])
    summary=dict(largest_supplier_share_by_currency=largest,observed_suppliers=len(suppliers),active_suppliers=None,eligible_historical_relationships=len(facts['relationships']),
                 single_source_materials=sum(m['observed_suppliers']==1 for m in materials),
                 supplier_delivery_risks=sum(s['risk']['level'] in ['CRITICAL','HIGH'] for s in suppliers),
                 volatile_materials=len({p['sku'] for p in evaluations if p['price_risk']=='HIGH'}),
                 procurement_recommendations=len(recommendations),spend_by_currency={r['currency']:r['value'] for r in spend if r['dimension']=='currency'},
                 top_supplier_shares=[r for r in spend if r['dimension']=='supplier' and r['share'] is not None and r['share']>=request.rules.concentration_warning])
    return dict(source=source,planning_context=context.model_dump(mode='json'),summary=summary,materials=materials,
                suppliers=suppliers,price_groups=prices,evaluations=evaluations,spend_evidence=spend,
                recommendations=recommendations,mrp_calculation_id=plan['integrated']['calculation_id'],
                rules=request.rules.model_dump(mode='json'),
                limitations=['Historical synthetic transaction prices are not current quotations; no realized savings or landed cost.',
                             'Every current manufacturing material has one observed supplier. Relative price competition, balanced composites and diversification are unavailable.',
                             'Formal approval, active status, MOQ, order multiples, capacity and quality are unavailable. Allocations remain UNVERIFIED.',
                             'Lead/OTD evidence is supplier-wide PO final-completion grain, not a material-specific guarantee. Fulfillment averages stock-unit line fractions.',
                             'All historical procurement orders before planning start are included, distinct from the inventory-policy historical window.',
                             'Forecast publication and production feasibility limitations of existing MRP remain; no supplier selection changes its parameters.'])


def preview(request):return encode(prepare_preview(request))


def allocate(request):
    value=prepare_preview(request)
    if request.expected_mrp_calculation_id is not None and request.expected_mrp_calculation_id!=value['mrp_calculation_id']:
        raise ValueError('MRP preview changed; re-evaluate sourcing before allocation')
    recommendation=next((r for r in value['recommendations'] if r['id']==request.recommendation_id),None)
    if recommendation is None:raise ValueError('Unknown current MRP recommendation; recalculate and select its exact ID')
    candidates=[]
    for row in value['evaluations']:
        if row['sku']!=recommendation['sku']:continue
        metrics=row['delivery'];p=row['price']
        candidates.append(Candidate(supplier=row['supplier'],sku=row['sku'],uom=row['uom'],currency=row['currency'],
                                    price_basis=p['basis'],relationship_evidence=row['evidence'],price=p['latest_price'],
                                    lead_days=metrics['lead_mean'],lead_samples=metrics['lead_samples'],otd=metrics['otd'],
                                    otd_samples=metrics['otd_samples'],composite=row['scorecard']['composite']))
    # MRP serializes dates/decimals; convert only into local allocation inputs, never mutate MRP.
    inputs={**recommendation,'week':date.fromisoformat(recommendation['week']),
            'required_material_date':date.fromisoformat(recommendation['required_material_date'])}
    result=allocation_preview(inputs,candidates,request.context.start_date,request.rules,request.currency)
    result.update(source=value['source'],mrp_calculation_id=value['mrp_calculation_id'],rules=value['rules'])
    return encode(result)
