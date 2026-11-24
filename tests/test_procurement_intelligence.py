"""Historical sourcing decisions, numerical constraints and read-only API contracts."""
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from sc_platform.procurement_intelligence.contracts import Candidate,Rules,PreviewRequest,AllocationRequest
from sc_platform.procurement_intelligence.engine import price_analysis,supplier_metrics,scorecard,spend_analysis,evidence,risk
from sc_platform.procurement_intelligence.allocation import allocation_preview
from sc_platform.procurement_intelligence.inputs import normalize
from sc_platform.procurement_intelligence.service import preview,allocate
from sc_platform.procurement_intelligence.routes import router
from sc_platform.erpnext_kpis.rules import line_delivery
from sc_platform.mrp.integration import IntegratedRequest,integrated_preview

START=date(2026,5,18)
RULES=Rules()


def tx(supplier='S',sku='RM',qty='10',price='2',currency='USD',uom='Kg',day=1,identity='L'):
    return dict(id=identity,order_id='P',supplier=supplier,sku=sku,uom=uom,currency=currency,
                qty=None if qty is None else D(qty),price=None if price is None else D(price),
                date=date(2026,1,day),basis='Historical PO stock-unit rate',category=None)


def order(identity='P',complete=True,promise=True,unknown_actual=False):
    created=date(2026,1,1)
    receipts=[dict(posting_date=date(2026,1,5),stock_qty=D(4))]
    if complete:receipts.append(dict(posting_date=date(2026,1,12),stock_qty=D(6)))
    if unknown_actual:receipts=[dict(posting_date=None,stock_qty=D(10))]
    delivery=line_delivery(dict(stock_qty=D(10)),receipts,START)
    return dict(id=identity,supplier='S',date=created,
                lines=[dict(delivery,sku='RM',uom='Kg',promised=date(2026,1,10) if promise else None,id=identity+'L')])


def metrics(n=3,**options):
    return supplier_metrics(dict(id='S',name='Supplier',quoted_lead_days='9'),[order(str(i),**options) for i in range(n)],RULES)


def candidate(supplier='S',**changes):
    return Candidate(**dict(supplier=supplier,sku='RM',uom='Kg',currency='USD',price_basis='Historical PO stock-unit rate',
                            relationship_evidence='Observed PO child',price=D(2),lead_days=D(7),lead_samples=10,
                            otd=D('.8'),otd_samples=10,composite=D(80),**changes))


def c(supplier='S',**changes):
    base=candidate(supplier).model_dump();base.update(changes);return Candidate(**base)


def recommendation(qty='100',uom='Kg',due=None):
    return dict(sku='RM',uom=uom,planned_order_receipts=D(qty),week=due or START+timedelta(days=21),
                supplier='S',lead_days=7,planned_order_release_date=START+timedelta(days=14))


def plans(candidates=None,rec=None,currency=None):
    return allocation_preview(rec or recommendation(),candidates if candidates is not None else [candidate()],START,RULES,currency)


@pytest.fixture(scope='module')
def actual():return preview(PreviewRequest(context={'start_date':START,'reschedule_overdue_work':True}))


def test_weighted_average_price_uses_value_over_quantity_not_line_mean():
    result=price_analysis([tx(qty='10',price='2'),tx(qty='30',price='4',day=2,identity='L2')])[0]
    assert result['weighted_average_price']==D('3.5') and result['average_price']==3
    assert result['quantity']==40 and result['value']==140
    assert result['latest_price']==4 and result['price_change']==1


def test_latest_day_aggregation_is_explicit_and_ties_not_arbitrary():
    rows=[tx(qty='10',price='2'),tx(qty='30',price='4',identity='B')]
    assert price_analysis(rows)[0]['latest_price']==D('3.5')
    assert price_analysis(rows)[0]['latest_line_ids']==['B','L']


@pytest.mark.parametrize('quantity',['0','-1','NaN',None])
def test_invalid_price_quantities_excluded(quantity):
    result=price_analysis([tx(qty=quantity)])[0]
    assert result['samples']==0 and result['excluded']==1
    assert result['weighted_average_price'] is None


@pytest.mark.parametrize('price',[None,'NaN','-1'])
def test_missing_or_invalid_prices_excluded(price):
    p=price_analysis([tx(price=price)])[0]
    assert p['latest_price'] is None
    assert spend_analysis([tx(price=price)])[0]['value'] is None


def test_currency_uom_sku_and_price_basis_groups_never_mixed():
    rows=[tx(),tx(supplier='B',currency='EUR'),tx(supplier='C',uom='Nos'),tx(supplier='D',sku='OTHER')]
    prices=price_analysis(rows)
    assert len(prices)==4
    assert scorecard(prices[0],prices,metrics(),RULES)['dimensions']['price'] is None
    totals={r['currency']:r['value'] for r in spend_analysis(rows) if r['dimension']=='currency'}
    assert totals=={'USD':60,'EUR':20}


def test_comparable_supplier_prices_have_explainable_relative_scores():
    rows=[tx(identity=str(i)) for i in range(3)]+[tx(supplier='B',price='4',identity='B'+str(i)) for i in range(3)]
    grouped={r['supplier']:r for r in price_analysis(rows)}
    a,b=grouped['S'],grouped['B']
    assert scorecard(a,[a,b],metrics(),RULES)['dimensions']['price']==100
    assert scorecard(b,[a,b],metrics(),RULES)['dimensions']['price']==50


def test_actual_lead_partial_completion_otd_and_delay():
    m=metrics()
    assert m['lead_mean']==11 and m['lead_median']==11 and m['lead_min']==m['lead_max']==11
    assert m['quote_lead_days']==9 and m['first_lead_mean']==4 and m['promised_lead_mean']==9
    assert m['otd']==0 and m['average_delay']==2 and m['partial_delivery_frequency']==1
    assert m['fulfillment']==1 and m['quality_score'] is None
    assert m['lead_samples']==3 and m['lead_events'][0]['completion_date']==date(2026,1,12)


def test_early_completed_delivery_is_on_time_zero_delay():
    po=order();po['lines'][0]['promised']=date(2026,1,20)
    m=supplier_metrics(dict(id='S',name='S',quoted_lead_days='9'),[po],RULES)
    assert m['otd']==1 and m['average_delay']==0


def test_missing_promise_keeps_lead_but_excludes_otd():
    m=metrics(promise=False)
    assert m['lead_samples']==3 and m['otd'] is None and m['otd_samples']==0
    assert m['excluded_otd_po_count']==3


def test_missing_actual_receipt_dates_are_not_assumed_fulfilled():
    m=metrics(unknown_actual=True)
    assert m['lead_samples']==0 and m['fulfillment'] is None and m['otd'] is None


def test_open_partial_receipt_is_censored_not_final_lead():
    m=metrics(complete=False)
    assert m['lead_samples']==0 and m['censored_po_count']==3
    assert m['fulfillment']==D('.4') and m['otd'] is None


def test_mixed_units_fulfillment_uses_dimensionless_line_fractions():
    po=order(complete=False)
    delivery=line_delivery(dict(stock_qty=D(100)),[dict(posting_date=date(2026,1,5),stock_qty=D(100))],START)
    po['lines'].append(dict(delivery,sku='OTHER',uom='Nos',promised=date(2026,1,10),id='other'))
    m=supplier_metrics(dict(id='S',name='S',quoted_lead_days='9'),[po],RULES)
    assert m['fulfillment']==D('.7')
    assert m['otd'] is None  # Whole PO not yet complete.


@pytest.mark.parametrize('n,level',[(0,'LOW EVIDENCE'),(2,'LOW EVIDENCE'),(3,'LIMITED EVIDENCE'),(9,'LIMITED EVIDENCE'),(10,'MORE RELIABLE SAMPLE')])
def test_configurable_sample_evidence_thresholds(n,level):assert evidence(n,RULES)==level


def test_missing_score_dimensions_do_not_silently_redistribute_weights():
    p=price_analysis([tx(identity=str(i)) for i in range(3)])[0]
    card=scorecard(p,[p],metrics(),RULES)
    assert card['dimensions']['price'] is None and card['composite'] is None
    assert card['weights']['price']==D('.3') and card['missing']==['price']
    assert card['quality'] is None
    weights=dict(price=D(0),delivery=D('.5'),lead=D('.25'),fulfillment=D('.25'))
    explicit=scorecard(p,[p],metrics(),Rules(weights=weights))
    assert explicit['composite'] is not None


def test_invalid_score_weights_and_thresholds_rejected():
    for values in [dict(weights={'price':D(1)}),dict(minimum_samples=10,reliable_samples=3),dict(critical_otd=D('.8'))]:
        with pytest.raises(ValidationError):Rules(**values)


@pytest.mark.parametrize('changes,reason',[
    ({'relationship_evidence':None},'relationship'),({'sku':'OTHER'},'SKU'),({'uom':'Nos'},'UOM'),
    ({'approved':False},'unapproved'),({'active':False},'inactive'),({'lead_samples':1},'Insufficient'),
    ({'lead_days':None},'Insufficient')])
def test_ineligible_candidates_are_excluded(changes,reason):
    result=plans([c(**changes)])
    assert reason in result['excluded_candidates'][0]['reason']
    assert result['plans'][0]['allocated_qty']==0


def test_supplier_id_and_native_constraint_validation():
    for values in [dict(supplier=''),dict(supplier=' '),dict(currency=''),dict(moq=D('1.0001'),constraint_evidence='test'),dict(capacity=D(10))]:
        with pytest.raises(ValidationError):c(**values)


def test_lowest_price_shortest_lead_and_reliability_choose_different_suppliers():
    result=plans([c('S',price=D(2),lead_days=D(10),otd=D('.7')),c('B',price=D(3),lead_days=D(4),otd=D('.8')),c('C',price=D(4),lead_days=D(6),otd=D('.99'))])
    strategies={p['strategy']:p for p in result['plans']}
    assert strategies['lowest_price']['allocations'][0]['supplier']=='S'
    assert strategies['shortest_lead']['allocations'][0]['supplier']=='B'
    assert strategies['highest_reliability']['allocations'][0]['supplier']=='C'
    for p in result['plans']:
        assert p['allocated_qty']+p['unallocated_qty']==100
        assert sum(a['qty'] for a in p['allocations'])==p['allocated_qty']
        assert all(a['qty']>0 for a in p['allocations'])


def test_capacity_moq_and_multiple_constraints_applied_only_with_evidence():
    result=plans([c('S',capacity=D(60),moq=D(20),multiple=D(10),constraint_evidence='Test-only verified fact'),
                  c('B',price=D(3),capacity=D(80),moq=D(20),multiple=D(10),constraint_evidence='Test-only verified fact')])
    p=result['plans'][0]
    assert [a['qty'] for a in p['allocations']]==[60,40]
    assert p['estimated_purchase_cost']==240 and p['unallocated_qty']==0
    assert result['plans'][-1]['allocated_qty']==0  # Constrained diversification deliberately unsupported.


def test_moq_prevents_small_overorder_and_capacity_can_leave_unallocated():
    p=plans([c(moq=D(200),constraint_evidence='Fact')])['plans'][0]
    assert p['allocated_qty']==0 and p['unallocated_qty']==100
    p=plans([c(capacity=D(40),constraint_evidence='Fact')])['plans'][0]
    assert p['allocated_qty']==40 and p['unallocated_qty']==60
    assert p['estimated_scenario_saving'] is None


def test_missing_capacity_moq_and_approval_are_explicit_unverified():
    p=plans()['plans'][0]
    assert p['status']=='UNVERIFIED'
    assert set(p['allocations'][0]['missing_constraints'])=={'moq','multiple','capacity','approved','active'}
    assert p['realized_saving'] is None and p['landed_cost'] is None
    assert p['allocation_kind'].startswith('Indicative heuristic')


def test_single_source_diversification_and_missing_balanced_score():
    result=plans([c(composite=None)])
    assert result['plans'][3]['status']=='UNAVAILABLE'
    assert result['plans'][4]['status']=='UNAVAILABLE'
    assert 'one' in result['plans'][4]['reason']


def test_diversification_preserves_native_quantity_and_cost():
    result=plans([c('S'),c('B',price=D(3))])['plans'][-1]
    assert [a['qty'] for a in result['allocations']]==[50,50]
    assert result['largest_supplier_share']==D('.5') and result['estimated_purchase_cost']==250


def test_diversification_tiny_nos_does_not_fake_two_sources():
    p=plans([c('S',uom='Nos'),c('B',uom='Nos')],recommendation(qty='1',uom='Nos'))['plans'][-1]
    assert p['status']=='UNAVAILABLE' and p['unallocated_qty']==1


def test_incompatible_currencies_require_explicit_selection_and_never_sum():
    candidates=[c('S'),c('B',currency='EUR',price=D(1))]
    result=plans(candidates)
    assert all(p['allocated_qty']==0 for p in result['plans'])
    usd=plans(candidates,currency='USD')['plans'][0]
    assert usd['allocations'][0]['supplier']=='S' and usd['estimated_purchase_cost']==200


def test_incompatible_price_bases_not_ranked():
    result=plans([c('S'),c('B',price_basis='Includes unknown freight')])
    assert all(p['allocated_qty']==0 for p in result['plans'])


def test_price_ties_are_explicit_and_not_claimed_unique_best():
    result=plans([c('S'),c('B')])['plans'][0]
    assert result['tied_best_candidates']==['B','S']
    assert 'not a unique-best' in result['tie_break']


def test_deadline_preserved_and_overdue_normal_supply_not_allocated():
    rec=recommendation(due=START)
    before=deepcopy(rec)
    result=plans(rec=rec)
    assert result['recommendation']==before and rec==before
    assert all(p['unallocated_qty']==100 for p in result['plans'])
    assert 'cannot arrive' in result['excluded_candidates'][0]['reason']
    assert result['confirmed'] is False


@pytest.mark.parametrize('qty',['-1','.0001','NaN'])
def test_invalid_requirement_quantity_fails(qty):
    with pytest.raises(ValueError):plans(rec=recommendation(qty=qty))


def test_duplicate_candidates_fail_no_double_allocation():
    with pytest.raises(ValueError,match='Duplicate'):plans([c(),c()])


def test_missing_purchase_price_does_not_become_zero_cost():
    result=plans([c(price=None)])
    assert result['plans'][0]['allocated_qty']==0
    assert result['plans'][1]['estimated_purchase_cost'] is None


def test_zero_requirement_empty_and_no_fake_saving():
    result=plans(rec=recommendation(qty='0'))
    assert all(p['status']=='EMPTY' and p['allocated_qty']==0 for p in result['plans'])


def test_source_normalization_rejects_unknown_supplier_and_po_child_uom():
    from sc_platform.mrp.inputs import load_dataset
    tables,_,_=load_dataset()
    tables=deepcopy(tables);tables['purchase_orders'][0]['supplier_id']=''
    with pytest.raises(ValueError,match='supplier'):normalize(tables,START)
    tables,_,_=load_dataset();tables=deepcopy(tables);tables['receipt_lines'][0]['stock_uom']='Nos'
    with pytest.raises(ValueError,match='UOM'):normalize(tables,START)


def test_actual_source_coverage_single_sourcing_and_prices(actual):
    assert actual['summary']['observed_suppliers']==5 and actual['summary']['active_suppliers'] is None
    assert actual['summary']['eligible_historical_relationships']==30
    assert actual['summary']['single_source_materials']==30
    assert actual['summary']['spend_by_currency']=={'USD':'6682167.61482'}
    assert all(r['scorecard']['composite'] is None for r in actual['evaluations'])
    assert all(len({p['supplier'] for p in actual['evaluations'] if p['sku']==m['sku']})==1 for m in actual['materials'])
    assert sum(p['samples'] for p in actual['price_groups'])==540
    assert all(r['category'] is None for p in actual['price_groups'] for r in p['history'])


def test_actual_supplier_sample_denominators_and_otd(actual):
    a,b,c,d,e=actual['suppliers']
    assert [r['lead_samples'] for r in actual['suppliers']]==[36,34,34,34,34]
    assert [r['on_time_po_count'] for r in actual['suppliers']]==[18,12,10,14,10]
    assert D(a['otd'])==D('.5') and D(a['lead_mean']).quantize(D('.000001'))==D('10.611111')
    assert all(r['quality_score'] is None for r in actual['suppliers'])
    assert all(r['risk']['level']!='LOW' for r in actual['suppliers'])


def test_mrp_quantities_dates_policy_and_leads_are_not_changed(actual):
    old=integrated_preview(IntegratedRequest(reschedule_overdue_work=True))
    assert actual['mrp_calculation_id']==old['integrated']['calculation_id']
    keys=['sku','uom','week','planned_order_receipts','planned_order_release_date','lead_days']
    assert [{k:r[k] for k in keys} for r in actual['recommendations']]==[{k:r[k] for k in keys} for r in old['integrated']['recommendations']]
    assert all(not r['confirmed'] for r in actual['recommendations'])


def test_actual_future_recommendation_has_indicative_cost_not_current_quote(actual):
    rec=next(r for r in actual['recommendations'] if r['sku'].endswith('RM-002') and r['week']=='2026-06-08')
    result=allocate(AllocationRequest(context=actual['planning_context'],recommendation_id=rec['id']))
    p=result['plans'][0]
    assert p['status']=='UNVERIFIED' and D(p['allocated_qty'])==D('39.650')
    assert D(p['estimated_purchase_cost'])==D('220.45400')
    assert p['estimated_scenario_saving']=='0.00000' and p['realized_saving'] is None
    assert p['allocations'][0]['mrp_lead_discrepancy_days']==0


def test_reproducibility_and_no_input_mutation(actual):
    request=PreviewRequest(context=actual['planning_context']);before=request.model_dump()
    assert preview(request)==actual and request.model_dump()==before
    candidates=[c('S'),c('B')];recs=recommendation();original=deepcopy((candidates,recs))
    assert plans(candidates,recs)==plans(candidates,recs)
    assert (candidates,recs)==original


def test_api_preview_allocation_identities_and_errors(actual,monkeypatch):
    app=FastAPI();app.include_router(router)
    body={'context':actual['planning_context']}
    with TestClient(app) as client:
        assert client.post('/api/procurement/intelligence/preview',json=body).json()==actual
        for kind,n in [('suppliers',5),('materials',30)]:
            response=client.get('/api/procurement/intelligence/'+kind,params={'planning_date':str(START)})
            assert response.status_code==200 and len(response.json()['items'])==n
        assert client.post('/api/procurement/allocation/preview',json={**body,'recommendation_id':'missing'}).status_code==422
        assert client.post('/api/procurement/intelligence/preview',json={'context':{**body['context'],'mode':'operational'}}).status_code==422
        assert client.post('/api/procurement/intelligence/preview',json={'context':{}}).status_code==422
        assert client.get('/api/procurement/intelligence/unknown',params={'planning_date':str(START)}).status_code==404
        import sc_platform.procurement_intelligence.routes as routes
        def missing(_):raise FileNotFoundError('test')
        monkeypatch.setattr(routes,'preview',missing)
        assert client.post('/api/procurement/intelligence/preview',json=body).status_code==503


def test_stale_mrp_identity_cannot_silently_change_allocation(actual):
    with pytest.raises(ValueError,match='MRP preview changed'):
        allocate(AllocationRequest(context=actual['planning_context'],recommendation_id=actual['recommendations'][0]['id'],expected_mrp_calculation_id='0'*64))
