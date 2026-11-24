from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from sc_platform.mrp.contracts import Demand, Item, Request, Supply
from sc_platform.mrp.engine import calculate
from sc_platform.mrp.inputs import load_dataset, prepare
from sc_platform.mrp.routes import router

START = date(2026, 5, 18)


def scenario(*, on_hand=0, allocated=0, safety=0, demand=10, forecast=0, supplies=(), horizon=1):
    req = Request(start_date=START, horizon_weeks=horizon, finished_products=["FG"])
    items = [Item(sku="FG", uom="Nos", warehouse="F", kind="finished", on_hand=0),
             Item(sku="RM", uom="Kg", warehouse="R", kind="raw", on_hand=on_hand,
                  allocated=allocated, safety_stock=safety, supplier="S", lead_days=9)]
    boms = [dict(id="B", sku="FG", output_qty="2")]
    lines = [dict(bom_id="B", sku="RM", qty="3", stock_uom="Kg")]
    demands = [Demand(sku="FG", week=START, forecast=forecast, confirmed=demand)]
    return req, items, boms, lines, demands, list(supplies)


@pytest.mark.parametrize("forecast,orders,effective,consumed", [(10,6,10,6), (6,10,10,6), (0,0,0,0)])
def test_forecast_consumption(forecast, orders, effective, consumed):
    result = calculate(*scenario(demand=orders, forecast=forecast))
    row = result["demand_and_production"][0]
    assert row["effective_demand"] == effective
    assert row["consumed_forecast"] == consumed


def test_delivered_cancelled_not_outstanding():
    args = list(scenario())
    args[4] = [Demand(sku="FG", week=START, confirmed=10, forecast=10, delivered=4, cancelled=2)]
    row = calculate(*args)["demand_and_production"][0]
    assert row["outstanding_orders"] == 4
    assert row["effective_demand"] == 6  # 4 outstanding plus 2 forecast not consumed by valid bookings.


def test_allocations_partial_supply_and_release():
    supply = Supply(id="P", sku="RM", due=START, ordered=12, received=7, cancelled=1)
    result = calculate(*scenario(on_hand=10, allocated=4, supplies=[supply]))
    r = result["materials"][0]
    assert r["opening_available"] == 6
    assert r["scheduled_receipts"] == 4
    assert r["gross_requirements"] == 15
    assert r["net_requirements"] == 5
    assert r["projected_balance"] == 0
    assert result["recommendations"][0]["planned_order_release_date"] == START - timedelta(days=9)
    assert result["recommendations"][0]["lead_time_shortage"]


def test_cross_week_late_arrival_and_conditional_vs_firm():
    supply = Supply(id="P", sku="RM", due=START+timedelta(days=9), ordered=20, received=5)
    result = calculate(*scenario(supplies=[supply], horizon=4))
    a,b,c,d = result["materials"]
    assert a["planned_order_receipts"] == 15
    assert a["firm_only_balance"] == -15
    assert b["scheduled_receipts"] == 0
    assert c["scheduled_receipts"] == 15  # Wednesday due is available following Monday.
    assert c["projected_balance"] == 15
    assert all(x["planned_order_receipts"] >= 0 for x in result["materials"])


def test_safety_floor_not_rebought_each_week():
    result = calculate(*scenario(safety=2, demand=0, horizon=4))
    assert [r["planned_order_receipts"] for r in result["materials"]] == [2,0,0,0]


def test_existing_fg_and_production_receipt():
    args = list(scenario())
    args[1][0] = args[1][0].model_copy(update={"on_hand": D(4), "allocated": D(1)})
    args[5] = [Supply(id="WO", sku="FG", due=START, ordered=4)]
    row = calculate(*args)["demand_and_production"][0]
    assert row["planned_production"] == 3
    assert row["scheduled_production"] == 4


def test_shared_component_and_bom_batch():
    args = list(scenario())
    args[0] = Request(finished_products=["FG", "FG2"], horizon_weeks=1)
    args[1].append(Item(sku="FG2", uom="Nos", warehouse="F", kind="finished", on_hand=0))
    args[2].append(dict(id="B2", sku="FG2", output_qty="1"))
    args[3].append(dict(bom_id="B2", sku="RM", qty="2", stock_uom="Kg"))
    args[4].append(Demand(sku="FG2", week=START, confirmed=5))
    result = calculate(*args)
    assert result["materials"][0]["gross_requirements"] == 25
    assert len(result["pegging"]) == 2


def test_invalid_uom_duplicate_supply_multilevel():
    args=list(scenario())
    args[3][0]["stock_uom"]="Meter"
    with pytest.raises(ValueError, match="UOM"):calculate(*args)
    args[3][0]["stock_uom"]="Kg"
    args[5]=[Supply(id="P",sku="RM",due=START,ordered=2)]*2
    with pytest.raises(ValueError,match="Duplicate supply"):calculate(*args)
    args[5]=[]
    args[3][0]["sku"]="FG"
    with pytest.raises(ValueError,match="multi-level"):calculate(*args)


def test_invalid_quantities_dates_and_keys():
    for field in ["allocated_stock","safety_stock"]:
        with pytest.raises(ValueError):Request(**{field:{"RM":"NaN"}})
    with pytest.raises(ValueError):Request(start_date=date(2026,5,19))
    with pytest.raises(ValueError):Supply(id="P",sku="RM",due=START,ordered=10,received=11)
    with pytest.raises(ValueError):Item(sku="X",uom="Nos",warehouse="F",kind="raw",on_hand=2,allocated=3)


def test_actual_bom_pilot_and_post_delivery():
    tables,_,_=load_dataset()
    fg="LNV-SYN-MFG-v1-FG-001"
    bom=[b for b in tables["boms"] if b["sku"]==fg]
    lines=[r for r in tables["bom_lines"] if r["bom_id"]==bom[0]["id"]]
    catalog={r["id"]:r for r in tables["items"]}
    req=Request(finished_products=[fg],horizon_weeks=1)
    items=[Item(sku=fg,uom="Nos",warehouse="F",kind="finished",on_hand=0)]
    for r in lines:
        items.append(Item(sku=r["sku"],uom=r["stock_uom"],warehouse="R",kind="raw",on_hand=0))
    demands=[Demand(sku=fg,week=START,confirmed=10)]
    before=calculate(req,items,bom,lines,demands,[])
    assert [x["gross_requirements"] for x in before["materials"]] == [
        D("14.270"),D("15.250"),D("19.340"),D("12.970"),D("20")]
    # Replay proposed full receipts, consume the calculated BOM and deliver eight.
    received={r["sku"]:r["planned_order_receipts"] for r in before["materials"]}
    assert all(received[r["sku"]]-r["gross_requirements"]==0 for r in before["materials"])
    produced=before["demand_and_production"][0]["planned_production"]
    assert produced-8==2
    items[0]=items[0].model_copy(update={"on_hand":produced-8})
    after=calculate(req,items,bom,lines,[Demand(sku=fg,week=START,confirmed=10,delivered=8)],[])
    assert after["demand_and_production"][0]["outstanding_orders"]==2
    assert after["demand_and_production"][0]["planned_production"]==0
    assert all(r["gross_requirements"]==0 for r in after["materials"])


def test_input_future_outcomes_not_used(tmp_path):
    # Adapter ignores future receipt and completion outcomes (frozen data copied in memory).
    import sc_platform.mrp.inputs as inputs
    from unittest.mock import patch
    request=Request(reschedule_overdue_work=True)
    original=inputs.prepare(request)
    tables,manifest,digest=inputs.load_dataset()
    for r in tables["purchase_receipts"]:
        if r["posting_date"]>=str(START):r["posting_date"]="2099-01-01"
    for r in tables["manufacturing_entries"]:
        if r["posting_date"]>=str(START):r["output_qty"]="999999"
    with patch.object(inputs,"load_dataset",return_value=(tables,manifest,digest)):
        altered=inputs.prepare(request)
    assert original==altered


def test_api_real_preview_repeatable_and_no_writes():
    app=FastAPI()
    app.include_router(router)
    with TestClient(app) as c:
        assert len(c.get("/api/mrp/options").json()["finished_products"])==10
        body={"reschedule_overdue_work":True}
        a=c.post("/api/mrp/preview",json=body)
        b=c.post("/api/mrp/preview",json=body)
        assert a.status_code==200
        assert a.json()==b.json()
        assert a.json()["source"]["classification"]=="SYNTHETIC"
        assert len(a.json()["materials"])==120
        assert c.post("/api/mrp/preview",json={"finished_products":["unknown"]}).status_code==422
        assert c.post("/api/mrp/preview",json={"start_date":"2026-11-09","horizon_weeks":4}).status_code==422


def test_api_missing_data(monkeypatch):
    import sc_platform.mrp.routes as routes
    def unavailable(*a,**k):raise FileNotFoundError()
    monkeypatch.setattr(routes,"prepare",unavailable)
    app=FastAPI();app.include_router(router)
    assert TestClient(app).post("/api/mrp/preview",json={}).status_code==503


def test_orders_only_no_forecast_dependency():
    req=Request(demand_policy="orders_only",reschedule_overdue_work=True)
    result=prepare(req,results=Path("/does-not-exist"))
    assert all(d.forecast==0 for d in result[3])


def test_overdue_supply_excluded_and_firm_materials_counted_once():
    args=list(scenario(supplies=[Supply(id="late",sku="RM",due=START-timedelta(days=1),ordered=99)]))
    result=calculate(*args,firm_requirements=[dict(sku="RM",uom="Kg",qty=D(2),week=START,work_order="W")])
    assert result["materials"][0]["gross_requirements"]==17
    assert result["materials"][0]["scheduled_receipts"]==0
    assert any("Overdue" in w for w in result["warnings"])


def test_split_scheduled_receipts_across_weeks_and_bom_output_uom():
    args=list(scenario(on_hand=0,horizon=4))
    args[5]=[Supply(id="PO-line-part1",sku="RM",due=START,ordered=10,received=5),
             Supply(id="PO-line-part2",sku="RM",due=START+timedelta(weeks=1),ordered=10)]
    rows=calculate(*args)["materials"]
    assert [r["scheduled_receipts"] for r in rows]==[5,10,0,0]
    assert rows[0]["planned_order_receipts"]==10
    assert rows[1]["projected_balance"]==10
    args[2][0]["stock_uom"]="Meter"
    with pytest.raises(ValueError,match="output UOM"):calculate(*args)


def test_production_offset_and_exact_decimal_residual():
    args=list(scenario(demand=1,horizon=4))
    args[0]=Request(finished_products=["FG"],horizon_weeks=4,production_lead_days=7)
    args[4]=[Demand(sku="FG",week=START+timedelta(weeks=1),confirmed=1)]
    rows=calculate(*args)
    assert rows["materials"][0]["gross_requirements"]==D("1.5")
    assert rows["materials"][1]["gross_requirements"]==0
    assert rows["pegging"][0]["required_date"]==START


def test_bom_coefficients_preserve_v1_evaluation_weights():
    from data.manufacturing_synthetic.bom import component_factors
    tables,_,_=load_dataset()
    factors=component_factors(tables["boms"],tables["bom_lines"])
    original={r["id"]:r for r in tables["boms"]}
    expected=[(original[r["bom_id"]]["sku"],r["sku"],D(r["qty"])) for r in tables["bom_lines"]]
    assert [(r["finished"],r["component"],r["factor"]) for r in factors]==expected
