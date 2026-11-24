from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal as D

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from sc_platform.mrp.contracts import Request, Item, Demand, Supply
from sc_platform.mrp.integration import IntegratedRequest, compare, integrated_preview
from sc_platform.mrp.routes import router, preview
from sc_platform.inventory_optimization.routes import optimization_preview
from sc_platform.inventory_optimization.contracts import Request as PolicyRequest

START=date(2026,5,18)


def inputs(on_hand=120, supply=(), demands=None):
    request=Request(horizon_weeks=4,finished_products=["FG"])
    items=[Item(sku="FG",uom="Nos",warehouse="F",kind="finished",on_hand=0),
           Item(sku="RM",uom="Kg",warehouse="R",kind="raw",on_hand=on_hand,
                supplier="Supplier",lead_days=7)]
    boms=[dict(id="B",sku="FG",output_qty="1",stock_uom="Nos")]
    lines=[dict(bom_id="B",sku="RM",qty="1",stock_uom="Kg")]
    demand=demands or [Demand(sku="FG",week=START,confirmed=100)]
    return request,items,boms,lines,demand,list(supply),[]


def policy(stock=120,**changes):
    return dict(sku="RM",uom="Kg",warehouse="R",on_hand=D(stock),allocated=D(0),
                status="HEALTHY",safety_stock=D(40),lead_days=D(7),lead_samples=5,
                lead_basis="Explicit integration test evidence",reorder_point=D(900),
                target_stock=D(2000),suggested_qty=D(8000),**changes)


def test_core_reserve_floor_and_carry_forward():
    result=compare(*inputs(),[policy()])
    base=result["baseline"]["materials"][0]
    rows=result["integrated"]["materials"]
    assert base["gross_requirements"]==100 and base["projected_balance"]==20
    assert rows[0]["planned_order_receipts"]==20
    assert rows[0]["projected_balance"]==40
    assert rows[1]["opening_available"]==40
    assert [r["planned_order_receipts"] for r in rows]==[20,0,0,0]
    assert result["integration_summary"]["incremental_procurement_by_uom"]=={"Kg":20}
    assert result["baseline"]["demand_and_production"]==result["integrated"]["demand_and_production"]


def test_confirmed_same_week_receipt_no_additional_purchase():
    supply=[Supply(id="P",sku="RM",due=START,ordered=50)]
    row=compare(*inputs(on_hand=100,supply=supply),[policy(100)])["integrated"]["materials"][0]
    assert row["net_available"]==50
    assert row["planned_order_receipts"]==0
    assert row["projected_balance"]==50


def test_late_receipt_does_not_cover_earlier_reserve_gap():
    supply=[Supply(id="P",sku="RM",due=START+timedelta(weeks=2),ordered=50)]
    result=compare(*inputs(on_hand=100,supply=supply),[policy(100)])
    a,b,c,d=result["integrated"]["materials"]
    assert a["scheduled_receipts"]==0 and a["planned_order_receipts"]==40
    assert b["opening_available"]==40 and b["planned_order_receipts"]==0
    assert c["scheduled_receipts"]==50 and c["projected_balance"]==90
    assert "LATE RELEASE" in result["comparison"][0]["risk_status"]


def test_partial_po_and_native_rounding():
    supply=[Supply(id="partial",sku="RM",due=START,ordered=80,received=30,cancelled=10)]
    result=compare(*inputs(on_hand=50,supply=supply),[policy(50)])
    row=result["integrated"]["materials"][0]
    assert row["scheduled_receipts"]==40
    assert row["planned_order_receipts"]==50
    assert row["firm_only_balance"]==-10
    assert row["projected_balance"]==40


def test_reporting_values_are_not_extra_demand_or_receipts():
    args=inputs()
    a=policy()
    b=policy()
    b.update(reorder_point=D("999999999"),target_stock=D("888888888"),suggested_qty=D("777777777"))
    first=compare(*args,[a])
    second=compare(*args,[b])
    assert first["integrated"]==second["integrated"]
    assert first["comparison"]==second["comparison"]
    assert first["integrated"]["materials"][0]["gross_requirements"]==100


@pytest.mark.parametrize("key,value", [("sku","rm"),("uom","Meter"),("warehouse","Other"),("on_hand",D(121))])
def test_unmatched_policy_retains_baseline_and_reason(key,value):
    p=policy()
    p[key]=value
    result=compare(*inputs(),[p])
    assert not result["policies"][0]["available"]
    assert result["policies"][0]["reason"]
    assert result["integrated"]["materials"]==result["baseline"]["materials"]
    assert "UNAVAILABLE" in result["comparison"][0]["risk_status"]


def test_missing_insufficient_duplicate_and_wrong_source_policy():
    for candidates in [[],[policy(),policy()],[policy(status_override=True)]]:
        if candidates and candidates[0].get("status_override"):
            candidates[0].update(status="INSUFFICIENT DATA",safety_stock=None,notes=["Not enough demand"])
        result=compare(*inputs(),candidates)
        assert result["integrated"]["materials"]==result["baseline"]["materials"]
        assert not result["policies"][0]["available"]
    result=compare(*inputs(),[policy()],source_error="Snapshot mismatch")
    assert result["policies"][0]["reason"]=="Snapshot mismatch"


def test_lead_mean_rounds_up_and_preserves_required_date():
    p=policy();p["lead_days"]=D("10.2")
    result=compare(*inputs(),[p])
    row=result["integrated"]["recommendations"][0]
    assert row["week"]==START
    assert row["planned_order_release_date"]==START-timedelta(days=11)
    assert row["earliest_feasible_receipt"]==START+timedelta(days=11)
    assert row["lead_time_shortage"]
    assert result["policies"][0]["effective_lead_days"]==11


def test_existing_engine_results_and_default_policy_date_unchanged():
    request=IntegratedRequest(reschedule_overdue_work=True)
    result=integrated_preview(request)
    assert result["baseline"]==preview(Request(reschedule_overdue_work=True))
    direct=optimization_preview(PolicyRequest(planning_date=START))
    policies={r["sku"]:r for r in direct["items"]}
    for p in result["policies"]:
        assert p["values"]==policies[p["sku"]]
        applied=next(i for i in result["integrated"]["opening_inventory"] if i["sku"]==p["sku"])
        assert applied["lead_days"]==p["effective_lead_days"]
        assert applied["lead_samples"]==p["values"]["lead_samples"]
        assert applied["safety_stock"]==p["values"]["safety_stock"]
    assert result["policy_parameters"]["planning_date"]==str(START)
    assert result["policy_source"]["as_of"]==result["source"]["as_of"]
    assert result==integrated_preview(request)


def test_november_reference_policy_recalculated_at_same_cutoff():
    result=integrated_preview(IntegratedRequest(start_date=date(2026,11,9),horizon_weeks=1,
                                               reschedule_overdue_work=True))
    p=next(p for p in result["policies"] if p["sku"].endswith("RM-001"))
    assert str(p["values"]["safety_stock"]).startswith("330.692073")
    assert result["baseline"]["demand_and_production"]==result["integrated"]["demand_and_production"]
    for c in result["comparison"]:
        assert c["baseline"]["gross_requirements"]==c["integrated"]["gross_requirements"]
        assert c["baseline"]["scheduled_receipts"]==c["integrated"]["scheduled_receipts"]


def test_policy_configuration_date_and_allocation_conflicts():
    for body in [
        {"policy":{"planning_date":"2026-11-09"}},
        {"policy":{"cohort":"finished_demand"}},
        {"policy":{"allocated_stock":{"LNV-SYN-MFG-v1-RM-001":"1"}}},
        {"safety_stock":{"LNV-SYN-MFG-v1-RM-001":"1"}},
    ]:
        with pytest.raises(ValueError):
            integrated_preview(IntegratedRequest(reschedule_overdue_work=True,**body))
    result=integrated_preview(IntegratedRequest(reschedule_overdue_work=True,policy={"service_level":".90"}))
    assert result["policy_parameters"]["planning_date"]==str(START)
    assert result["policy_parameters"]["service_level"]=="0.90"


def test_insufficient_source_history_is_not_verified_zero_floor():
    result=integrated_preview(IntegratedRequest(start_date=date(2024,11,18),
                                               horizon_weeks=1,demand_policy="orders_only"))
    assert result["integration_summary"]["unavailable_policy_components"]==30
    assert result["baseline"]["materials"]==result["integrated"]["materials"]
    assert all(not p["available"] and p["values"]["safety_stock"] is None for p in result["policies"])


def test_allocations_shared_identically_and_inputs_not_mutated():
    request=IntegratedRequest(reschedule_overdue_work=True,
                             allocated_stock={"LNV-SYN-MFG-v1-RM-001":"1"})
    result=integrated_preview(request)
    p=next(p for p in result["policies"] if p["sku"].endswith("RM-001"))
    assert D(p["values"]["allocated"])==D(1)
    args=inputs()
    before=deepcopy(args)
    compare(*args,[policy()])
    assert args==before


def test_api_contracts_errors_and_baseline_compatibility():
    app=FastAPI();app.include_router(router)
    with TestClient(app) as client:
        body={"reschedule_overdue_work":True}
        response=client.post("/api/mrp/integrated-preview",json=body)
        assert response.status_code==200
        assert response.json()["baseline"]==client.post("/api/mrp/preview",json=body).json()
        assert client.post("/api/mrp/integrated-preview",json={**body,"policy":{"planning_date":"2026-11-09"}}).status_code==422
        assert response.json()["integration_summary"]["unavailable_policy_components"]==0


def test_horizon_procurement_delta_equals_sum_of_weekly_changes():
    supply=[Supply(id="week2",sku="RM",due=START+timedelta(weeks=1),ordered=10)]
    demand=[Demand(sku="FG",week=START,confirmed=100),
            Demand(sku="FG",week=START+timedelta(weeks=1),confirmed=50)]
    result=compare(*inputs(on_hand=120,supply=supply,demands=demand),[policy()])
    changes=[c["additional_planned_receipt"] for c in result["comparison"]]
    assert changes[:2]==[20,20]
    total=result["integration_summary"]
    assert sum(changes)==total["incremental_procurement_by_uom"]["Kg"]
    assert total["integrated_procurement_by_uom"]["Kg"]-total["baseline_procurement_by_uom"]["Kg"]==sum(changes)


def test_computed_fractional_floor_keeps_precision_and_native_purchase_increment():
    p=policy();p['safety_stock']=D('40.0004')
    row=compare(*inputs(),[p])['integrated']['materials'][0]
    assert row['safety_stock']==D('40.0004')
    assert row['net_requirements']==D('20.0004')
    assert row['planned_order_receipts']==D('20.001')
    assert row['projected_balance']==D('40.001')


def test_missing_lead_evidence_is_unavailable_and_finished_policy_is_not_applied():
    p=policy();p['lead_days']=None
    result=compare(*inputs(),[p])
    assert not result['policies'][0]['available']
    assert result['baseline']['materials']==result['integrated']['materials']
    p=policy();finished={**p,'sku':'FG','uom':'Nos','warehouse':'F','on_hand':D(0)}
    result=compare(*inputs(),[p,finished])
    assert [p['sku'] for p in result['policies']]==['RM']
    assert result['baseline']['demand_and_production']==result['integrated']['demand_and_production']
