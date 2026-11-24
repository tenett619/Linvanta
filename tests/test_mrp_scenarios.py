"""Dated and deterministic scenario acceptance checks; no live systems or database writes."""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal as D

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError

from sc_platform.mrp.contracts import Request, Demand, Item, Supply
from sc_platform.mrp.integration import IntegratedRequest, integrated_preview
from sc_platform.mrp.routes import preview, router
from sc_platform.inventory_optimization.routes import optimization_preview
from sc_platform.inventory_optimization.contracts import Request as PolicyRequest
from sc_platform.mrp.scenario_contracts import AnalysisRequest, PlanningContext, Scenario
from sc_platform.mrp.scenarios import analyze, stress_demands, delay_supplies, forecast_audit
from sc_platform.mrp.scenario_metrics import procurement_attribution, lead_risks

START=date(2026,5,18)


def request(**context):
    return AnalysisRequest(context={'start_date':START,'reschedule_overdue_work':True,**context},
                           scenarios=[{'name':'A'},{'name':'B','service_level':'.99','demand_multiplier':'1.10','delay_days':7},
                                      {'name':'C','service_level':'.90','demand_multiplier':'.90'}])


@pytest.fixture(scope='module')
def analysis():
    return analyze(request())


def variants(analysis,group):
    return [analysis['results'][ref['calculation_id']] for ref in analysis['sensitivity'][group]]


def test_explicit_shared_context_required_and_week_aligned(analysis):
    with pytest.raises(ValidationError):PlanningContext()
    for body in [{'start_date':'2026-05-19'}, {'start_date':START,'as_of_date':START}]:
        with pytest.raises(ValidationError):PlanningContext(**body)
    context=analysis['planning_context']
    assert context['start_date']=='2026-05-18' and context['as_of_date']=='2026-05-17'
    assert context['forecast_data_cutoff']=='2026-05-17'
    for result in analysis['results'].values():
        assert result['source']['as_of']==result['policy_source']['as_of']==context['as_of_date']
        assert result['planning_context']==context
        assert all(date.fromisoformat(r['week']).weekday()==0 for r in result['integrated']['materials'])
        assert all(date.fromisoformat(h['week'])<START for p in result['policies'] if p['values'] for h in p['values']['demand_history'])


def test_operational_mode_fails_before_reading_historical_data(monkeypatch):
    import sc_platform.mrp.scenarios as module
    monkeypatch.setattr(module,'prepare',lambda _:pytest.fail('Operational mode read synthetic adapter'))
    with pytest.raises(ValueError,match='Operational scenarios unavailable'):
        analyze(request(mode='operational',start_date=date(2026,11,23)))


def test_forecast_publication_not_fabricated_and_future_actuals_unused(analysis):
    assert analysis['forecast']['status']=='RETROSPECTIVE RECONSTRUCTION'
    assert analysis['forecast']['generated_at'] is None
    assert 'unverified' in analysis['forecast']['availability']
    assert all('actual' not in row for result in analysis['results'].values() for row in result['demand_evidence'])


def test_future_forecast_training_and_duplicate_coverage_fail(monkeypatch):
    import sc_platform.mrp.scenarios as module
    row=dict(target='finished_demand',model='XGBoost pooled',forecast_origin=str(START),horizon_weeks='4',
             sku='FG',train_through=str(START),target_through='2026-06-14')
    monkeypatch.setattr(module,'records',lambda _:[row])
    with pytest.raises(ValueError,match='strictly before'):forecast_audit(Request(),{'forecast_hash':'x'})
    row['train_through']='2026-05-17'
    monkeypatch.setattr(module,'records',lambda _:[row,row])
    with pytest.raises(ValueError,match='duplicate'):forecast_audit(Request(),{'forecast_hash':'x'})


def test_future_policy_history_rejected(monkeypatch):
    import sc_platform.mrp.scenarios as module
    original=module.prepare_policy
    def future(config):
        observations,source,assumptions=original(config)
        observations[0]=observations[0].model_copy(update={'demand_dates':[*observations[0].demand_dates[:-1],START]})
        return observations,source,assumptions
    monkeypatch.setattr(module,'prepare_policy',future)
    with pytest.raises(ValueError,match='future'):analyze(request())


def test_service_sensitivity_monotonic_and_other_inputs_identical(analysis):
    results=variants(analysis,'service_level')
    assert [D(r['scenario']['service_level']) for r in results]==[D('.90'),D('.95'),D('.99')]
    for low,high in zip(results,results[1:]):
        assert low['baseline']==high['baseline']
        assert low['integrated']['demand_and_production']==high['integrated']['demand_and_production']
        assert low['integrated']['pegging']==high['integrated']['pegging']
        assert low['supply_evidence']==high['supply_evidence']
        for a,b in zip(low['policies'],high['policies'],strict=True):
            assert D(a['values']['safety_stock'])<=D(b['values']['safety_stock'])
            assert a['values']['lead_days']==b['values']['lead_days']
            assert a['values']['demand_history']==b['values']['demand_history']
        for unit in low['summary']['integrated_procurement_by_uom']:
            assert D(low['summary']['integrated_procurement_by_uom'][unit])<=D(high['summary']['integrated_procurement_by_uom'][unit])
    assert analysis['service_safety_monotonic']


def test_base_scenario_reuses_unchanged_engines(analysis):
    base=analysis['results'][analysis['reference']]
    old=integrated_preview(IntegratedRequest(reschedule_overdue_work=True))
    for name in ['baseline','integrated']:
        assert base[name]['materials']==old[name]['materials']
        assert base[name]['demand_and_production']==old[name]['demand_and_production']
    assert base['policies']==old['policies']
    assert preview(Request(reschedule_overdue_work=True))==old['baseline']
    assert base['summary']['integrated_procurement_by_uom']=={'Kg':'216.479','Meter':'1391.582','Nos':'5568'}
    independent=optimization_preview(PolicyRequest(planning_date=START))
    assert [p['values'] for p in base['policies']]==independent['items']


def row(sku,week,qty,uom='Kg',**extra):
    return dict(sku=sku,week=week,warehouse='RAW',uom=uom,planned_order_receipts=D(qty),
                gross_requirements=D(0),scheduled_receipts=D(0),safety_stock=D(0),shortage=D(0),
                planned_order_release_date=None,**extra)


def test_timing_shifts_are_not_net_increases_or_double_counted():
    weeks=[START,START+timedelta(weeks=1)]
    a=[row('RM',weeks[0],10),row('RM',weeks[1],0)]
    b=[row('RM',weeks[0],0),row('RM',weeks[1],10)]
    result=procurement_attribution(a,b)
    assert result['by_uom']['Kg']==dict(gross_additions=10,gross_reductions=10,net_increment=0,timing_reallocation=10)
    assert [r['incremental_procurement'] for r in result['weekly']]==[-10,10]


def test_attribution_does_not_pair_different_skus_or_sum_incompatible_units():
    a=[row('A',START,10),row('B',START,0),row('C',START,0,uom='Nos')]
    b=[row('A',START,0),row('B',START,10),row('C',START,5,uom='Nos')]
    result=procurement_attribution(a,b)
    assert result['by_uom']['Kg']['timing_reallocation']==0
    assert result['by_uom']['Nos']['net_increment']==5
    assert set(result['by_uom'])=={'Kg','Nos'}


def test_attribution_identity_changes_fail():
    with pytest.raises(ValueError,match='coverage'):procurement_attribution([row('A',START,1)],[])
    with pytest.raises(ValueError,match='identities'):
        procurement_attribution([row('A',START,1)],[row('A',START,1,uom='Nos')])


def test_actual_attribution_reconciles_net_and_retains_drivers(analysis):
    for result in analysis['results'].values():
        for group in result['attribution']['by_sku']:
            assert D(group['gross_additions'])-D(group['gross_reductions'])==D(group['net_increment'])
        for unit,metrics in result['attribution']['by_uom'].items():
            summary=result['summary']
            assert D(metrics['net_increment'])==D(summary['integrated_procurement_by_uom'][unit])-D(summary['baseline_procurement_by_uom'][unit])
        assert all(r['drivers'] for r in result['attribution']['weekly'])
        recommendations=result['integrated']['recommendations']
        assert len(recommendations)==len({(r['sku'],r['week']) for r in recommendations})


@pytest.mark.parametrize('multiplier',['.90','1','1.10','1.20'])
def test_stress_applies_once_to_unconsumed_forecast_only(multiplier):
    original=[Demand(sku='FG',week=START,forecast=100,confirmed=40,delivered=10,backlog=7)]
    before=deepcopy(original)
    changed,evidence=stress_demands(original,D(multiplier),'consume_forecast')
    assert changed[0].forecast==D(40)+D(60)*D(multiplier)
    assert changed[0].confirmed==40 and changed[0].delivered==10 and changed[0].backlog==7
    assert evidence[0]['original_forecast']==100
    assert evidence[0]['stress_increment']==(D(multiplier)-1)*60
    assert original==before
    # A different scenario starts from the original, never the preceding scenario output.
    assert stress_demands(original,D(multiplier),'consume_forecast')==(changed,evidence)


def test_stress_never_scales_confirmed_orders_or_orders_only_demand():
    demand=[Demand(sku='FG',week=START,forecast=30,confirmed=40)]
    assert stress_demands(demand,D('1.2'),'consume_forecast')[0]==demand
    assert stress_demands(demand,D('1.2'),'orders_only')[0]==demand


def test_stress_recalculates_mps_gross_and_preserves_historical_policies(analysis):
    results=variants(analysis,'demand')
    assert [D(r['scenario']['demand_multiplier']) for r in results]==[D('.9'),D(1),D('1.1'),D('1.2')]
    assert [D(r['summary']['planned_production']) for r in results]==sorted(D(r['summary']['planned_production']) for r in results)
    for result in results:
        assert result['policies']==results[1]['policies']
        assert all(D(r['planned_order_receipts'])>=0 for r in result['integrated']['materials'])
        for evidence,mps in zip(result['demand_evidence'],result['integrated']['demand_and_production'],strict=True):
            assert evidence['confirmed']==mps['confirmed_orders']
            assert D(mps['effective_demand'])==D(mps['outstanding_orders'])+max(D(0),D(evidence['stressed_forecast'])-D(evidence['confirmed']))+D(evidence['backlog'])


def supply_inputs():
    items=[Item(sku='A',kind='raw',uom='Kg',warehouse='R',on_hand=0,supplier='S1'),
           Item(sku='B',kind='raw',uom='Kg',warehouse='R',on_hand=0,supplier='S2'),
           Item(sku='FG',kind='finished',uom='Nos',warehouse='F',on_hand=0)]
    supplies=[Supply(id='one',sku='A',due=START,ordered=20,received=5),
              Supply(id='two',sku='B',due=START,ordered=10),
              Supply(id='old',sku='A',due=START-timedelta(days=3),ordered=10),
              Supply(id='WO',sku='FG',due=START,ordered=10)]
    return supplies,items


@pytest.mark.parametrize('days',[0,3,7,14])
def test_delays_only_selected_eligible_raw_po_receipts(days):
    supplies,items=supply_inputs();before=deepcopy(supplies)
    scenario=Scenario(name='delay',delay_days=days,suppliers=['S1'],components=['A'])
    changed,evidence=delay_supplies(supplies,items,START,scenario)
    assert changed[0].due==START+timedelta(days=days)
    assert changed[0].ordered-changed[0].received==15
    assert changed[1:]==supplies[1:]
    assert evidence[2]['original_overdue'] and not evidence[2]['affected']
    assert evidence[3]['source_kind']=='EXISTING WORK ORDER'
    assert supplies==before


def test_delay_selectors_intersect_and_unknown_entities_fail():
    supplies,items=supply_inputs()
    assert delay_supplies(supplies,items,START,Scenario(name='x',delay_days=7,suppliers=['S1'],components=['B']))[0]==supplies
    for values in [{'suppliers':['unknown']},{'components':['FG']}]:
        with pytest.raises(ValueError):delay_supplies(supplies,items,START,Scenario(name='x',**values))


def test_delay_does_not_reschedule_production_or_change_lead_history(analysis):
    results=variants(analysis,'supplier_delay')
    for result in results:
        assert result['integrated']['demand_and_production']==results[0]['integrated']['demand_and_production']
        assert result['integrated']['pegging']==results[0]['integrated']['pegging']
        for a,b in zip(result['policies'],results[0]['policies'],strict=True):
            assert a['values']['lead_days']==b['values']['lead_days']
            assert a['values']['safety_stock']==b['values']['safety_stock']
    assert any(D(r['incremental_procurement'])<0 for r in results[-1]['versus_reference']['weekly'])
    assert any(D(r['incremental_procurement'])>0 for r in results[-1]['versus_reference']['weekly'])
    assert results[-1]['summary']['shortage_periods']>=results[0]['summary']['shortage_periods']


@pytest.mark.parametrize('firm,lead,release_offset,samples,expected',[
    (-1,10,-3,5,'CRITICAL'),(0,10,-3,5,'HIGH'),(0,1,3,5,'MEDIUM'),(0,1,10,5,'LOW'),(-1,10,-3,0,'INSUFFICIENT DATA')])
def test_explicit_risk_classes_and_historical_overdue_reference(firm,lead,release_offset,samples,expected):
    required=START+timedelta(days=7)
    release=START+timedelta(days=release_offset)
    row=dict(sku='A',week=required,warehouse='R',uom='Kg',supplier='S',planned_order_receipts=D(10),
             planned_order_release_date=release,lead_days=lead,earliest_feasible_receipt=START+timedelta(days=lead),firm_only_balance=D(firm))
    policy=dict(sku='A',available=True,values=dict(lead_days=D(lead),lead_samples=samples,lead_basis='Observed'))
    risks=lead_risks(PlanningContext(start_date=START),dict(recommendations=[row],pegging=[]),[policy])
    assert risks[0]['classification']==expected
    assert risks[0]['overdue_days']==max(0,-release_offset)
    assert risks[0]['decision_date']==START and risks[0]['planning_as_of_date']==START-timedelta(days=1)
    assert not risks[0]['confirmed'] and risks[0]['required_material_date']==required


def test_combined_and_identical_scenarios_deterministic_and_input_unmodified():
    req=request();before=req.model_dump()
    one=analyze(req);two=analyze(req)
    assert one==two and req.model_dump()==before
    repeated=AnalysisRequest(context=req.context,scenarios=[Scenario(name='one'),Scenario(name='two')])
    result=analyze(repeated)
    assert result['requested'][0]['calculation_id']==result['requested'][1]['calculation_id']
    b=one['results'][one['requested'][1]['calculation_id']]
    assert D(b['scenario']['service_level'])==D('.99') and b['scenario']['delay_days']==7
    assert any(s['affected'] for s in b['supply_evidence'])


@pytest.mark.parametrize('scenario',[{'service_level':'.5'},{'demand_multiplier':'2'},{'delay_days':-3},
                                     {'delay_days':100},{'suppliers':['S','S']},{'name':''}])
def test_invalid_scenario_parameters(scenario):
    with pytest.raises(ValidationError):Scenario(**{'name':'x',**scenario})


def test_empty_early_orders_only_scenario_has_no_invented_purchase_or_risk():
    r=analyze(AnalysisRequest(context={'start_date':'2024-11-18','demand_policy':'orders_only','horizon_weeks':1},scenarios=[{'name':'empty'}]))
    for result in r['results'].values():
        assert not result['lead_risks']
        assert result['summary']['critical_components']==0
        assert all(D(q)==0 for q in result['summary']['integrated_procurement_by_uom'].values())
        assert all(not p['available'] for p in result['policies'])
    assert r['forecast']['status']=='NOT USED'


def test_api_contract_clear_errors_no_lifespan_writes():
    app=FastAPI();app.include_router(router)
    with TestClient(app) as client:
        response=client.post('/api/mrp/scenario-analysis',json=request().model_dump(mode='json'))
        assert response.status_code==200
        assert response.json()['source']['classification']=='SYNTHETIC'
        assert client.post('/api/mrp/scenario-analysis',json={'context':{},'scenarios':[{'name':'x'}]}).status_code==422
        invalid=request(mode='operational').model_dump(mode='json')
        error=client.post('/api/mrp/scenario-analysis',json=invalid)
        assert error.status_code==422 and 'Operational scenarios unavailable' in error.json()['detail']


def test_source_mismatch_is_rejected(monkeypatch):
    import sc_platform.mrp.scenarios as module
    original=module.prepare_policy
    def mismatched(config):
        observations,source,assumptions=original(config)
        return observations,{**source,'as_of':'2026-11-08'},assumptions
    monkeypatch.setattr(module,'prepare_policy',mismatched)
    with pytest.raises(ValueError,match='same source'):analyze(request())


def test_api_missing_artifact_has_actionable_503(monkeypatch):
    import sc_platform.mrp.routes as routes
    def missing(_):raise FileNotFoundError('missing source')
    monkeypatch.setattr(routes,'analyze',missing)
    app=FastAPI();app.include_router(router)
    with TestClient(app) as client:
        response=client.post('/api/mrp/scenario-analysis',json=request().model_dump(mode='json'))
        assert response.status_code==503
        assert 'artifact is unavailable' in response.json()['detail']


def test_scenario_numeric_aliases_and_selector_order_are_reproducible():
    req=AnalysisRequest(context={'start_date':START,'reschedule_overdue_work':True},scenarios=[
        {'name':'one','service_level':'.950','demand_multiplier':'1.00'},
        {'name':'two','service_level':'.95','demand_multiplier':'1'}])
    result=analyze(req)
    assert result['requested'][0]['calculation_id']==result['requested'][1]['calculation_id']


def test_confirmed_delay_moves_only_actual_receipt_week_and_preserves_earlier_shortage():
    from sc_platform.mrp.engine import calculate
    context=Request(start_date=START,finished_products=['FG'],horizon_weeks=4)
    items=[Item(sku='FG',uom='Nos',warehouse='F',kind='finished',on_hand=0),
           Item(sku='RM',uom='Kg',warehouse='R',kind='raw',on_hand=0,supplier='S',lead_days=14)]
    demand=[Demand(sku='FG',week=START,confirmed=10)]
    supplies=[Supply(id='PO',sku='RM',due=START,ordered=10)]
    delayed,evidence=delay_supplies(supplies,items,START,Scenario(name='delay',delay_days=7))
    result=calculate(context,items,[{'id':'B','sku':'FG','output_qty':'1','stock_uom':'Nos'}],
                     [{'bom_id':'B','sku':'RM','qty':'1','stock_uom':'Kg'}],demand,delayed)
    first,second,*_=result['materials']
    assert first['scheduled_receipts']==0 and first['firm_only_balance']==-10
    assert first['planned_order_receipts']==10 and first['lead_time_shortage']
    assert second['scheduled_receipts']==10
    assert evidence[0]['original_due']==START


def test_existing_975_percent_policy_setting_can_be_shared_without_conflict():
    result=analyze(request(service_level='.975'))
    assert D(result['results'][result['reference']]['scenario']['service_level'])==D('.975')
    assert len(result['sensitivity']['service_level'])==3  # Requested 90/95/99 comparison remains fixed.
