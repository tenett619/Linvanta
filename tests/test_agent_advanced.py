import json

from fastapi.testclient import TestClient

from sc_platform.agent.entities import match
from sc_platform.agent.evaluate import FIXTURE, score
from sc_platform.agent.ollama import Ollama, Settings
from sc_platform.agent.provenance import warnings_for
from sc_platform.agent.service import respond
from sc_platform.agent.tools import Fact, Result, Tools
from sc_platform.mvp.api import create_app
from test_agent import DEFINITIONS, INVENTORY, KPIS, ScriptedModel, call


def test_resolution_ranks_exact_partial_and_requires_fuzzy_confirmation():
    options = [{"value": "LNV-TEST-SKU-PANEL", "label": "Packaged industrial control panel"},
               {"value": "LNV-TEST-SKU-PCBCTRL", "label": "Motor control board"},
               {"value": "LNV-TEST-SKU-AL6061", "label": "6061 aluminum billet"}]
    assert match("  PANEL ", options) == ("resolved", options[:1])
    assert match("铝材", options) == ("resolved", options[2:])
    assert match("control", options) == ("clarify", options[:2])
    assert match("panell", options) == ("clarify", options[:1])
    assert match("nonexistent", options) == ("missing", [])


def test_canonical_duplicate_and_snapshot_pinning(monkeypatch):
    tools = Tools()
    seen = []

    def read(args):
        seen.append(args.snapshot_id)
        return Result([Fact("Stock", "0 Nos")], {
            "source": "erpnext_inventory", "snapshot_id": 3, "company": "Test",
            "currency": "USD", "extracted_at": "2026-11-13T08:00:00Z", "stale": False,
        })

    monkeypatch.setattr(tools, "inventory", read)
    model = ScriptedModel([
        {"tool_calls": [call(INVENTORY, "{}")]},
        {"tool_calls": [call(INVENTORY, ' { "snapshot_id": 3 } ', "two")]},
        {"content": ""},
        {"content": '{"facts":["F1"]}'},
    ])
    result = respond(model, tools, "Get the same stock.", [])
    assert seen == [None]
    assert [event["status"] for event in result["execution"]] == ["completed", "duplicate"]


def test_ambiguous_tool_does_not_read_stock(monkeypatch):
    tools = Tools()
    monkeypatch.setattr(tools, "catalog", lambda *a: ([{"value": "A", "label": "control panel"},
                                                       {"value": "B", "label": "control board"}], {"snapshot_id": 3}))
    monkeypatch.setattr(tools, "inventory", lambda _: (_ for _ in ()).throw(AssertionError("stock queried")))
    result = respond(ScriptedModel([{"tool_calls": [call(INVENTORY, '{"sku":"control"}')]}]),
                     tools, "Check control stock", [])
    assert result["clarifications"][0]["status"] == "clarify"
    assert result["tools_used"] == []
    assert "Which item" in result["answer"]


def test_provenance_warnings_distinguish_time_company_and_currency():
    first = {"source": "erpnext_inventory", "snapshot_id": 3, "company": "A", "currency": "USD",
             "extracted_at": "2026-11-13T07:49:08Z", "stale": True}
    second = {"source": "erpnext_analytics", "snapshot_id": 1, "company": "B", "currency": "BRL",
              "extracted_at": "2026-11-13T08:00:19Z", "stale": False}
    warnings = " ".join(warnings_for([first, second]))
    assert all(term in warnings for term in ("historical", "different snapshots", "different companies", "different currencies"))


def test_stream_emits_ordered_execution_events(monkeypatch, tmp_path):
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls: Settings(
        "http://127.0.0.1:11434/v1", "qwen3.5:9b", 3)))
    messages = iter([{"tool_calls": [call(DEFINITIONS, '{"metric":"days_of_inventory"}')]},
                     {"content": ""}, {"content": '{"facts":["F1"]}'}])
    monkeypatch.setattr(Ollama, "complete", lambda *_: next(messages))
    with TestClient(create_app(tmp_path / "demo.sqlite")) as client:
        response = client.post("/api/assistant/chat/stream", json={"question": "Define days of inventory"})
    events = [json.loads(line) for line in response.text.splitlines()]
    assert [event["type"] for event in events] == ["planning", "tool", "tool", "answer"]
    assert [event["event"]["status"] for event in events[1:3]] == ["running", "completed"]
    assert events[-1]["answer"]["tools_used"] == [DEFINITIONS]


def test_benchmark_deterministically_rejects_wrong_values():
    cases = json.loads(FIXTURE.read_text())
    assert len(cases) >= 30
    example = next(case for case in cases if case["id"] == "k01")
    reply = {"execution": [{"tool": KPIS, "status": "completed",
                             "arguments": {"snapshot_id": 1, "category": "inventory"}}],
             "facts": [{"label": "Total inventory value", "value": "99999 USD"}], "answer": "99999 USD"}
    result = score(example, reply)
    assert result["tool_selection"] and result["tool_arguments"]
    assert not result["numerical_answer"] and not result["grounded_answer"]
