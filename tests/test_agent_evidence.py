import json
from datetime import date
from decimal import Decimal

import pytest

from sc_platform.agent.evidence import open_lines, rank_risks, supplier_rows, supplier_section
from sc_platform.agent.evaluate import FIXTURE, score
from sc_platform.agent.service import respond
from sc_platform.agent.tools import OpenOrderArgs, Tools
from sc_platform.erpnext_analytics.load import OUTPUT
from test_agent import KPIS, ScriptedModel, call

PO = "get_open_purchase_orders"


def test_supplier_tie_uses_exact_counts_and_includes_ineligible_masters():
    def vendor(name, count, total):
        return {"supplier": name, "supplier_on_time_delivery_rate": Decimal(count) / total,
                "supplier_delivery_performance": {"on_time_completed_lines": count, "completed_lines_with_due_date": total}}

    rows = supplier_rows([vendor("A", 1, 3), vendor("B", 2, 6), vendor("C", 34, 100)],
                         [{"name": name, "supplier_name": name} for name in "ABCD"])
    first = supplier_section(rows, 0, 2)
    second = supplier_section(rows, 2, 2)
    assert "tie" in first["summary"] and first["summary"].endswith("A, B.")
    assert [row["supplier"] for row in first["rows"]] == ["A", "B"]
    assert first["coverage"]["next_offset"] == 2 and first["coverage"]["omitted"] == 2
    assert second["coverage"]["next_offset"] is None and second["coverage"]["ineligible"] == 1
    assert second["rows"][-1]["final_rate"] is None


def test_stock_join_never_uses_projected_stock_or_a_different_warehouse():
    today = date(2026, 11, 13)

    def delivery(item, warehouse, quantity=10):
        return {"ordered": quantity, "received": 2,
                "line": {"name": item, "item_code": item, "warehouse": warehouse, "schedule_date": today,
                         "stock_uom": "Nos"}}

    def stock(item, warehouse, actual, reserved):
        return {"item_code": item, "warehouse": warehouse, "actual_qty": actual, "stock_uom": "Nos",
                "projected_qty": 16, "reserved_stock": reserved}

    rows, unknown = open_lines([
        {"name": "PO", "supplier": "A", "status": "To Receive", "deliveries": [
            delivery("PANEL", "FG"), delivery("A", "FG"), delivery("B", "FG"), delivery("C", "FG"),
            delivery("unknown", "FG", None),
        ]},
    ], [stock("PANEL", "FG", 0, 0), stock("A", "WIP", 0, 0),
        stock("B", "FG", None, 0), stock("C", "FG", 5, 5)], today)
    assert unknown == 1
    assert [row["sku"] for row in rows if row["zero_stock"]] == ["PANEL"]
    assert rows[0]["actual"] == 0 and rows[0]["projected"] == 16 and rows[0]["outstanding"] == 8
    assert {row["sku"]: row["actual"] for row in rows} == {"PANEL": 0, "A": None, "B": None, "C": 5}
    assert rank_risks(rows, [])[0]["tier"] == 1
    assert len(rank_risks(rows, [])) == 1


@pytest.mark.parametrize("case_id, name, args", [
    ("r01", KPIS, {"category": "supplier"}),
    ("r02", PO, {"mode": "zero_stock"}),
    ("r03", PO, {"mode": "risk"}),
    ("r04", KPIS, {"category": "supplier", "limit": 2}),
    ("r05", PO, {"limit": 3, "offset": 3}),
    ("r06", KPIS, {"category": "supplier", "date_from": "2000-01-01", "date_to": "2000-01-02"}),
])
def test_saved_snapshot_evidence_is_independent_of_model_fact_selection(case_id, name, args):
    if not OUTPUT.is_file():
        pytest.skip("Local analytics snapshot is absent")
    question = next(row for row in json.loads(FIXTURE.read_text()) if row["id"] == case_id)
    model = ScriptedModel([{"tool_calls": [call(name, json.dumps(args))]}, {"content": ""}])
    result = respond(model, Tools(), question["question"], [])
    checks = score(question, result)
    assert checks["grounded_answer"] and checks["snapshot_consistency"]
    assert not checks["unsupported_claim"]
    assert all(section["source"]["snapshot_id"] == 1 for section in result["sections"])


def test_open_order_limit_validation_and_out_of_range():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        OpenOrderArgs.model_validate({"limit": 101})
    if not OUTPUT.is_file():
        pytest.skip("Local analytics snapshot is absent")
    result = Tools().run(PO, '{"offset":200}')
    assert result.coverage["total"] == 13 and result.coverage["returned"] == 0
    assert result.coverage["next_offset"] is None
    assert result.sections[0]["rows"] == []


def test_equivalent_calls_do_not_render_duplicate_supplier_tables():
    if not OUTPUT.is_file():
        pytest.skip("Local analytics snapshot is absent")
    model = ScriptedModel([{"tool_calls": [
        call(KPIS, '{"category":"supplier"}'),
        call(KPIS, '{"category":"supplier","limit":50}', "second"),
    ]}, {"content": ""}])
    reply = respond(model, Tools(), "Compare our suppliers.", [])
    assert len(reply["sections"]) == 1
    assert reply["sections"][0]["coverage"]["returned"] == 5
