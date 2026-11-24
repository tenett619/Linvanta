# Agent evaluation

The benchmark fixture at `tests/fixtures/agent_benchmark.json` specifies 35
questions with independently selected tools, entities, source scopes, expected
values where available, and answer criteria. It covers exact and partial lookup,
Chinese and English, financial and delivery KPIs, warehouse shares, multi-tool
requests, ambiguity, missing rows and snapshots, unsupported metrics and
invalid arguments.

Run from the repository root with the existing snapshots and `qwen3.5:9b` available at the inference
endpoint selected in `.env`. The same fixture can be run on local or tailnet
Ollama without changing questions or scoring.

```sh
.venv/bin/python -B -m pytest -q
evaluation_root="$(mktemp -d)"
.venv/bin/python -B -m sc_platform.agent.evaluate --output "$evaluation_root/agent-evaluation.json"
npm --prefix frontend run build
```

Repeat `--case ID` to select cases while investigating a miss. The JSON report
records each check, duration, selected facts, source metadata and execution
events. The benchmark uses exact checks on source-backed facts and answer
requirements. There is no model judge. An execution can finish successfully
and still miss the expected answer.

| Measure | Rule |
| --- | --- |
| Tool selection | Expected tools were attempted. Successful calls use only the expected tools or entity lookup. |
| Tool arguments | Expected argument values appear on successful relevant calls. |
| Entity resolution | The expected canonical identifier was returned, or the case elicited clarification. |
| Numerical answer | Selected facts match the fixture's exact label suffix and formatted value. |
| Grounded answer | Required facts and behavior are present, including limitations and warnings. |
| Unsupported claim | Checks predefined risky phrases and whether a refusal returns facts. This is a narrow probe. |
| Snapshot consistency | Source types match, expected snapshot IDs appear, citations carry timestamps and freshness, and mixed stores generate a warning. |
| Execution success | The local request finishes without an agent transport error. |
| Average latency | Mean wall time per question, including model calls and local tool reads. |

Rates use eligible cases as their denominators. For example, numerical accuracy
is measured only on cases with expected numerical facts. Mocked deterministic
tests cover schema rejection, ambiguity, duplicate suppression, provenance and
stream event order. The live suite measures Qwen's ability to route requests
and select facts, which can vary between runs. Fixture values use the local
test company's reconciled inventory and analytics snapshots.

Phase 6B.1 adds six cases to the original 35. The new checks validate the
supplier comparison, strict zero-stock list and broad risk questions used
in Chrome, plus supplier and PO pagination and an empty delivery cohort.
Structured evidence checks compare counts, selected exact decimal values,
source extraction times and required rows. Deterministic tests use scripted
tool calls against saved snapshots to isolate the calculation and rendering
contracts from the model's routing. The live benchmark measures both.
