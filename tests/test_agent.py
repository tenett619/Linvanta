import json
from types import SimpleNamespace

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import ValidationError

from sc_platform.agent.ollama import AgentError, Ollama, Settings
from sc_platform.agent.service import respond
from sc_platform.agent.tools import Fact, Result, Tools
from sc_platform.mvp.api import create_app

SETTINGS = Settings("http://127.0.0.1:11434/v1", "qwen3.5:9b", 3)
INVENTORY = "get_inventory_balances"
KPIS = "get_supply_chain_kpis"
DEFINITIONS = "get_kpi_definitions"


def call(name, arguments, ident="call_1"):
    return {"type": "function", "id": ident, "function": {"name": name, "arguments": arguments}}


class ScriptedModel:
    def __init__(self, replies, iterations=3):
        self.replies = iter(replies)
        self.settings = Settings(SETTINGS.base_url, SETTINGS.model, iterations)
        self.requests = []

    def complete(self, messages, tools=None):
        self.requests.append((list(messages), tools))
        return next(self.replies)


@pytest.mark.parametrize(("name", "args"), [
    (INVENTORY, '{"sku":" " }'),
    (INVENTORY, '{"snapshot_id":"3"}'),
    (INVENTORY, '{"sql":"select *"}'),
    (KPIS, '{"category":"unknown"}'),
    (KPIS, '{"category":"procurement","date_from":"2026-10-01","date_to":"2026-09-01"}'),
    (DEFINITIONS, '{"metric":"made_up"}'),
])
def test_tool_schemas_reject_invalid_inputs(name, args):
    tools = Tools()
    assert all(schema["function"]["parameters"]["additionalProperties"] is False for schema in tools.schemas())
    with pytest.raises(ValidationError):
        tools.run(name, args)


def test_multiple_rounds_and_verified_rendering(monkeypatch):
    tools = Tools()
    monkeypatch.setattr(tools, "inventory", lambda _: Result(
        [Fact("Actual stock", "0 Nos")],
        {"source": "erpnext_inventory", "snapshot_id": 3, "extracted_at": "2026-11-13T07:49:08Z"},
    ))
    model = ScriptedModel([
        {"tool_calls": [call(INVENTORY, '{"snapshot_id":3}')]},
        {"tool_calls": [call(DEFINITIONS, '{"metric":"inventory_turnover"}', "call_2")]},
        {"content": "Unverified value 999"},
        {"content": '{"facts":["F1","F2","F999","F1"],"answer":"999"}'},
    ])
    result = respond(model, tools, "Check inventory and turnover.", [])
    assert result["tools_used"] == [INVENTORY, DEFINITIONS]
    assert result["sources"][0]["snapshot_id"] == 3
    assert "0 Nos" in result["answer"] and "Unavailable" in result["answer"]
    assert "999" not in result["answer"]
    assert model.requests[1][0][-1]["tool_call_id"] == "call_1"
    assert model.requests[-1][1] is None


def test_invalid_calls_are_blocked_and_loop_is_bounded(monkeypatch):
    tools = Tools()
    monkeypatch.setattr(tools, "inventory", lambda _: pytest.fail("invalid tool should not execute"))
    model = ScriptedModel([
        {"tool_calls": [call("run_shell", "{}"), call(INVENTORY, '{"snapshot_id":false}', "call_2")]},
        {"tool_calls": [call("run_shell", "{}", "call_3")]},
    ], iterations=2)
    result = respond(model, tools, "Run a shell command.", [])
    assert result["tools_used"] == [] and result["sources"] == []
    assert "iteration limit" in result["answer"]
    assert "Invalid arguments" in result["answer"]
    assert len(model.requests) == 2


def test_rejects_repeated_call_id():
    tools = Tools()
    model = ScriptedModel([{"tool_calls": [call(DEFINITIONS, "{}"), call(DEFINITIONS, "{}")]}])
    with pytest.raises(AgentError, match="identifier"):
        respond(model, tools, "List definitions", [])


def test_real_read_only_tools_and_historical_snapshot(monkeypatch):
    from sc_platform.erpnext_analytics.load import OUTPUT
    from sc_platform.inventory.config import DEFAULT_STORE

    if not OUTPUT.is_file() or not DEFAULT_STORE.is_file():
        pytest.skip("Local lab snapshots are absent")
    monkeypatch.setenv("ERPNEXT_BASE_URL", "http://127.0.0.1:8080")
    monkeypatch.setenv("LINVANTA_ERPNEXT_COMPANY", "Linvanta Test Company")
    monkeypatch.delenv("LINVANTA_ERP_INVENTORY_DB", raising=False)
    tools = Tools()
    inventory = tools.run(INVENTORY, '{"sku":"LNV-TEST-SKU-PANEL","warehouse":"Finished Goods - LTC","snapshot_id":3}')
    assert inventory.source["snapshot_id"] == 3
    assert any(f.value == "0.00 USD" and f.label.endswith("Stock value") for f in inventory.facts)
    historical = tools.run(INVENTORY, '{"snapshot_id":2}')
    assert historical.source["snapshot_id"] == 2
    kpis = tools.run(KPIS, '{"category":"inventory","snapshot_id":1}')
    assert kpis.source["snapshot_id"] == 1
    assert any(f.value == "21077.10 USD" for f in kpis.facts)
    assert any(f.label == "Inventory turnover" and f.reason for f in kpis.facts)


class Response:
    def __init__(self, body, status=200):
        self.status_code = status
        self.body = body

    def json(self):
        return self.body


def test_ollama_transport():
    replies = iter([Response({"data": [{"id": SETTINGS.model}]}),
                    Response({"choices": [{"message": {"content": '{"facts":[]}'}}]})])
    seen = []

    def request(method, url, **kwargs):
        seen.append((method, url, kwargs))
        return next(replies)

    client = Ollama(SETTINGS, SimpleNamespace(request=request))
    client.ready()
    assert client.complete([])["content"] == '{"facts":[]}'
    assert seen[0][1].endswith("/v1/models")
    assert seen[1][2]["json"]["response_format"]["type"] == "json_object"
    assert all(not req[2]["allow_redirects"] for req in seen)


def test_connection_failure_is_sanitized():
    def request(*args, **kwargs):
        raise requests.ConnectionError("internal address or credentials")

    with pytest.raises(AgentError, match="Local Ollama is unreachable") as failure:
        Ollama(SETTINGS, SimpleNamespace(request=request)).ready()
    assert "credentials" not in str(failure.value)


def test_api_routes(monkeypatch, tmp_path):
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls: SETTINGS))
    monkeypatch.setattr(Ollama, "ready", lambda _: None)
    replies = iter([
        {"tool_calls": [call(DEFINITIONS, json.dumps({"metric": "days_of_inventory"}))]},
        {"content": ""},
        {"content": '{"facts":["F1"]}'},
    ])
    monkeypatch.setattr(Ollama, "complete", lambda *_: next(replies))
    with TestClient(create_app(tmp_path / "demo.sqlite3")) as client:
        assert client.get("/api/assistant/status").json()["ready"]
        assert client.post("/api/assistant/chat", json={"question": " "}).status_code == 422
        assert client.post("/api/assistant/chat", json={"question": "x", "history": [{"role": "system", "content": "x"}]}).status_code == 422
        response = client.post("/api/assistant/chat", json={"question": "What is days of inventory?"})
        assert response.status_code == 200
        assert response.json()["tools_used"] == [DEFINITIONS]
        assert "Representative" in response.json()["answer"] or "representative" in response.json()["answer"]

        def offline(*_):
            raise AgentError("Local Ollama is unreachable.")

        monkeypatch.setattr(Ollama, "ready", offline)
        monkeypatch.setattr(Ollama, "complete", offline)
        assert not client.get("/api/assistant/status").json()["ready"]
        assert client.post("/api/assistant/chat", json={"question": "Check stock"}).status_code == 503


def test_configuration_blocks_external_hosts(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example.com/v1")
    with pytest.raises(AgentError, match="configured AI provider"):
        Settings.from_env()


@pytest.mark.parametrize("base", [
    "http://worker.private.ts.net/v1",
    "https://worker.private.ts.net.evil.example/v1",
    "https://worker.private.ts.net:8443/v1",
    "https://user@worker.private.ts.net/v1",
    "https://worker.private.ts.net/v1?redirect=yes",
])
def test_ollama_rejects_unsafe_remote_urls(monkeypatch, base):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_BASE_URL", base)
    with pytest.raises(AgentError):
        Settings.from_env()


def test_tailnet_uses_https_and_never_retries_locally(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_BASE_URL", "https://worker.private.ts.net/v1")
    monkeypatch.setenv("LLM_API_KEY", "irrelevant-cloud-key")
    settings = Settings.from_env()
    requests_seen = []

    def request(method, url, **options):
        requests_seen.append((method, url, options))
        raise requests.ConnectionError("connection details")

    with pytest.raises(AgentError, match="Remote Ollama is unreachable.*Tailscale") as exc:
        Ollama(settings, SimpleNamespace(request=request)).ready()
    assert settings.inference_location == "tailnet"
    assert exc.value.status == 503
    assert len(requests_seen) == 1
    assert requests_seen[0][1] == "https://worker.private.ts.net/v1/models"
    assert requests_seen[0][2]["headers"] == {}
    assert requests_seen[0][2]["allow_redirects"] is False


def test_cloud_requires_explicit_provider_and_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(AgentError):
        Settings.from_env()
    monkeypatch.setenv("LLM_API_KEY", "example-test-key")
    settings = Settings.from_env()
    seen = []

    def request(method, url, **options):
        seen.append(options)
        return Response({"choices": [{"message": {"content": '{"facts":[]}'}}]})

    assert settings.inference_location == "cloud"
    assert "example-test-key" not in repr(settings)
    Ollama(settings, SimpleNamespace(request=request)).complete([])
    assert seen[0]["headers"] == {"Authorization": "Bearer example-test-key"}
    assert "reasoning_effort" not in seen[0]["json"]


def test_partial_remote_failure_keeps_evidence_and_actionable_error(monkeypatch):
    tools = Tools()
    monkeypatch.setattr(tools, "inventory", lambda _: Result([Fact("Actual stock", "0 Nos")]))

    class OfflineAfterTool(ScriptedModel):
        def complete(self, messages, tools=None):
            try:
                return super().complete(messages, tools)
            except StopIteration:
                raise AgentError("Remote Ollama is unreachable. Check Tailscale.") from None

    model = OfflineAfterTool([{"tool_calls": [call(INVENTORY, "{}")]}])
    result = respond(model, tools, "Read stock", [])
    assert result["tools_used"] == [INVENTORY]
    assert "0 Nos" in result["answer"]
    assert "Remote Ollama is unreachable. Check Tailscale." in result["answer"]


def test_ollama_recovers_once_from_upstream_tool_markup_error():
    bad = Response({}, 500)
    bad.text = r'{"error":{"message":"expected element type \u003cfunction\u003e but have \u003cparameter\u003e"}}'
    valid = Response({"choices": [{"message": {"tool_calls": [call(INVENTORY, "{}")]}}]})
    replies = iter([bad, valid])
    calls = []

    def request(method, url, **options):
        calls.append((url, options["json"]))
        return next(replies)

    settings = Settings("https://worker.private.ts.net/v1", SETTINGS.model, 3)
    messages = [{"role": "system", "content": "Read only."}, {"role": "user", "content": "Check stock."}]
    result = Ollama(settings, SimpleNamespace(request=request)).complete(messages, Tools().schemas())
    assert result["tool_calls"][0]["function"]["name"] == INVENTORY
    assert len(calls) == 2 and calls[0][0] == calls[1][0]
    assert "named JSON arguments" in calls[1][1]["messages"][0]["content"]
