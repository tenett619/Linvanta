from datetime import date, timedelta
from decimal import Decimal as D, localcontext
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from sc_platform.inventory_optimization.contracts import Observation, Request
from sc_platform.inventory_optimization.engine import calculate, deviation, policy_levels, Z_VALUES
from sc_platform.inventory_optimization.inputs import prepare
from sc_platform.inventory_optimization.routes import router
from sc_platform.mrp.contracts import Item, Supply

START=date(2026,11,9)


def observation(sku="RM", demand=None, on_hand=10, allocated=0, leads=None,
                quote=7, cost=2, supplies=(), **kwargs):
    history=[D(str(x)) for x in (demand if demand is not None else [8,12]*4)]
    dates=[START-timedelta(weeks=len(history)-i) for i in range(len(history))]
    item=Item(sku=sku,uom="Kg",warehouse="R",kind="raw",supplier="S",on_hand=on_hand,allocated=allocated)
    return Observation(item=item,name=sku,demand=history,demand_dates=dates,
                       lead_days=[D(str(x)) for x in (leads if leads is not None else [7]*5)],
                       quoted_lead_days=quote,unit_cost=cost,supplies=list(supplies),**kwargs)


def row(obs, **params):
    return calculate(Request(**params),[obs])["items"][0]


@pytest.mark.parametrize("level,z", [(".90","1.282"),(".95","1.645"),(".975","1.960"),(".99","2.326")])
def test_service_z_and_stable_safety(level,z):
    r=row(observation(),service_level=D(level))
    expected=D(z)*deviation([D(8),D(12)]*4)
    assert abs(r["safety_stock"]-expected)<D("1e-24")
    assert r["z"]==D(z)


def test_variable_lead_formula_units_and_target():
    leads=[D(7),D(14),D(7),D(14),D(7)]
    obs=observation(leads=leads)
    r=row(obs,review_weeks=2)
    l=sum(leads)/len(leads)/7
    sl=deviation([x/7 for x in leads])
    expected=D("1.645")*(l*deviation(obs.demand)**2+D(10)**2*sl**2).sqrt()
    assert abs(r["safety_stock"]-expected)<D("1e-24")
    assert abs(r["reorder_point"]-(10*l+expected))<D("1e-24")
    assert abs(r["target_stock"]-(10*(l+2)+expected))<D("1e-24")
    assert r["method"]=="Demand and lead-time variability"


def test_available_position_partial_receipts_and_quantity():
    supply=Supply(id="PO",sku="RM",due=START,ordered=8,received=3,cancelled=1)
    r=row(observation(on_hand=D("10.001"),allocated=D("2.001"),supplies=[supply]))
    assert r["available"]==8
    assert r["confirmed_incoming"]==4
    assert r["inventory_position"]==12
    assert r["suggested_qty"]>=r["target_stock"]-12
    assert r["suggested_qty"]%D(".001")==0
    assert r["coverage_weeks"]==D(".8")


def test_dated_incoming_prevents_false_critical():
    early=Supply(id="PO",sku="RM",due=START,ordered=100)
    r=row(observation(on_hand=1,demand=[10]*8,supplies=[early]))
    assert r["status"]!="CRITICAL"
    assert r["first_shortage_date"] is None
    assert r["suggested_qty"]==0


def test_late_supply_exposes_gap_without_duplicate_purchase():
    late=Supply(id="PO",sku="RM",due=START+timedelta(days=8),ordered=100)
    r=row(observation(on_hand=1,demand=[10]*8,supplies=[late]))
    assert r["status"]=="CRITICAL"
    assert r["first_shortage_date"]==START
    assert r["expected_shortage_qty"]>0
    assert r["suggested_qty"]==0
    with localcontext() as context:
        context.prec=38
        assert r["shortage_value_proxy"]==r["expected_shortage_qty"]*2


def test_overdue_supply_not_credited():
    late=Supply(id="late",sku="RM",due=START-timedelta(days=1),ordered=100)
    r=row(observation(supplies=[late]))
    assert r["confirmed_incoming"]==0
    assert r["overdue_incoming"]==100


def test_zero_and_near_zero_demand_safe():
    r=row(observation(demand=[0]*8))
    assert r["coverage_weeks"] is None and r["cv"] is None
    assert r["suggested_qty"]==0 and r["safety_stock"]==0
    assert r["slow_moving"] and r["status"]=="EXCESS"
    tiny=row(observation(demand=[D(".0001")]*8))
    assert tiny["cv"] is None and tiny["suggested_qty"] is None
    assert tiny["status"]=="INSUFFICIENT DATA"


def test_intermittent_demand_and_xyz_classes():
    assert row(observation(demand=[9,11]*4))["xyz"]=="X"
    assert row(observation(demand=[4,16]*4))["xyz"]=="Y"
    r=row(observation(demand=[0,20]*4))
    assert r["xyz"]=="Z" and r["intermittent"]
    assert any("Intermittent" in x for x in r["risks"])


def test_abc_boundaries_missing_cost_and_selected_scope():
    a=observation("A",demand=[80]*8,cost=1)
    b=observation("B",demand=[15]*8,cost=1)
    c=observation("C",demand=[5]*8,cost=1)
    result=calculate(Request(),[a,b,c])
    assert [r["abc"] for r in result["items"]]==["A","B","C"]
    assert calculate(Request(selected_skus=["C"]),[a,b,c])["items"][0]["abc"]=="C"
    assert result["matrix"]["AX"]==1


@pytest.mark.parametrize("cost",[0,None])
def test_missing_or_zero_cost_never_fabricated(cost):
    r=row(observation(cost=cost))
    assert r["abc"] is None
    assert r["annual_consumption_value"] is None
    assert r["inventory_value_proxy"] is None
    assert r["suggested_qty"]==row(observation(cost=2))["suggested_qty"]


def test_lead_fallbacks_and_insufficient_demand():
    r=row(observation(leads=[7]*4),lead_variability="combined")
    assert r["method"]=="Demand variability only"
    assert any("five" in x for x in r["notes"])
    r=row(observation(leads=[],quote=14))
    assert r["lead_weeks"]==2 and r["suggested_qty"] is not None
    r=row(observation(leads=[],quote=None))
    assert r["status"]=="INSUFFICIENT DATA" and r["suggested_qty"] is None
    r=row(observation(demand=[10]*3))
    assert r["suggested_qty"] is None and r["xyz"] is None


def test_moq_and_multiple_require_real_source():
    r=row(observation(on_hand=0,demand=[10]*8,moq=D(30),order_multiple=D(7),
                      constraint_source="Approved unit-test supplier constraint"))
    assert r["suggested_qty"]==35
    with pytest.raises(ValueError,match="documented source"):
        observation(moq=10)


def test_residual_variability_selection_and_fallback():
    r=row(observation(forecast_errors=[D(0)]*8),demand_variability="forecast_error")
    assert r["uncertainty_standard_deviation"]==0
    assert "residual" in r["variability_basis"]
    r=row(observation(forecast_errors=[D(0)]),demand_variability="forecast_error")
    assert r["uncertainty_standard_deviation"]==r["demand_standard_deviation"]
    assert any("eight" in x for x in r["notes"])


def test_long_lead_high_variability_and_no_negative_suggestions():
    a=row(observation(demand=[0,100]*4,leads=[7,35,14,42,28]))
    b=row(observation(on_hand=100000))
    assert a["safety_stock"]>0 and a["expected_shortage_qty"]>0
    assert b["suggested_qty"]==0
    assert b["status"]=="EXCESS"


def test_precision_reproducibility_and_input_immutability():
    obs=observation(on_hand=D("10.123"),allocated=D(".001"))
    before=obs.model_dump()
    a=calculate(Request(),[obs])
    assert a==calculate(Request(),[obs])
    assert obs.model_dump()==before
    assert a["items"][0]["available"]==D("10.122")


def test_uom_supply_and_invalid_parameters():
    with pytest.raises(ValueError,match="UOM"):
        observation(supplies=[Supply(id="p",sku="RM",due=START,ordered=D(".0001"))])
    with pytest.raises(ValueError):Request(service_level=".92")
    with pytest.raises(ValueError):Request(abc_a=".95",abc_b=".8")
    with pytest.raises(ValueError):Request(xyz_x=2,xyz_y=1)
    with pytest.raises(ValueError):Request(allocated_stock={"RM":"NaN"})
    with pytest.raises(ValueError,match="SKU"):calculate(Request(selected_skus=["other"]),[observation()])


def test_future_and_missing_week_rejected():
    obs=observation()
    obs.demand_dates[-1]=START
    with pytest.raises(ValueError,match="future"):row(obs)
    obs=observation()
    obs.demand_dates[0]-=timedelta(weeks=1)
    with pytest.raises(ValueError,match="unobserved"):row(obs)


def test_explicit_lead_scenario_does_not_keep_empirical_variance():
    r=row(observation(leads=[7,14,21,28,35]),lead_time_override_days={"RM":14})
    assert r["lead_weeks"]==2 and r["lead_samples"]==0
    assert r["method"]=="Demand variability only"


def test_api_real_dataset_and_mrp_compatibility():
    app=FastAPI();app.include_router(router)
    with TestClient(app) as c:
        assert len(c.get("/api/inventory/optimization/options").json()["skus"])==40
        a=c.post("/api/inventory/optimization/preview",json={})
        b=c.post("/api/inventory/optimization/preview",json={})
        assert a.status_code==200 and a.json()==b.json()
        v=a.json()
        assert v["summary"]["sku_count"]==30
        assert sum(v["matrix"].values())==30
        assert v["source"]["classification"]=="SYNTHETIC"
        assert v["turnover"]["value"] is None
        fg=c.post("/api/inventory/optimization/preview",json={"cohort":"finished_demand"}).json()
        assert fg["summary"]["insufficient_count"]==10
        assert not fg["recommendations"]
        assert c.post("/api/inventory/optimization/preview",json={"selected_skus":["bad"]}).status_code==422


def test_forecast_residual_adapter_and_no_future_knowledge():
    request=Request(planning_date=date(2026,5,18),demand_variability="forecast_error")
    original=prepare(request)
    import sc_platform.inventory_optimization.inputs as adapter
    tables,manifest,digest=adapter.load_dataset()
    for r in tables["supplier_lead_times"]:
        if r["final_receipt"]>="2026-05-18":
            r["final_days"]="999"
    # Pure stock contract still loads its own original manifest; future lead outcomes must not affect adapter result.
    with patch.object(adapter,"load_dataset",return_value=(tables,manifest,digest)):
        altered=prepare(request)
    assert original==altered
    result=calculate(request,original[0])
    assert all(any("eight" in n for n in r["notes"]) for r in result["items"])


def test_missing_artifact_error(monkeypatch):
    import sc_platform.inventory_optimization.routes as routes
    def missing(*a,**k):raise FileNotFoundError()
    monkeypatch.setattr(routes,"prepare",missing)
    app=FastAPI();app.include_router(router)
    assert TestClient(app).post("/api/inventory/optimization/preview",json={}).status_code==503


def test_finished_supply_preserves_original_overdue_wo_dates():
    from sc_platform.mrp.inputs import load_dataset
    observations,_,_=prepare(Request(cohort="finished_demand"))
    tables,_,_=load_dataset()
    dates={r["id"]:date.fromisoformat(r["planned_finish"]) for r in tables["work_orders"]}
    for obs in observations:
        for supply in obs.supplies:
            assert supply.due==dates[supply.id]
    assert any(s.due<START for o in observations for s in o.supplies)
