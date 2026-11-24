# AI Analyst

AI Analyst answers questions about published ERPNext inventory and supply
chain analytics from the Linvanta sidebar. FastAPI sends model requests to the
configured provider. The browser calls only Linvanta.

## Configuration

The Mac deployment uses Windows Ollama over HTTPS through Tailscale Serve.
Set the following values in the Git-ignored `.env`. Replace the example
hostname with the Windows machine's Tailscale Serve hostname.

```dotenv
LLM_PROVIDER=ollama
LLM_BASE_URL=https://windows.example-tailnet.ts.net/v1
LLM_MODEL=qwen3.5:9b
LLM_MAX_TOOL_ITERATIONS=3
```

Both devices must be connected to the tailnet and permitted by its access
rules. The backend validates TLS, disables redirects and proxy inheritance,
and sends no Ollama API key. If the selected endpoint fails, the assistant
reports that failure and keeps the same endpoint. Linvanta does not poll the
local Ollama server when configured for tailnet inference.

To switch back to Mac Ollama, set `LLM_BASE_URL=http://127.0.0.1:11434/v1`,
keep `LLM_PROVIDER=ollama`, and restart FastAPI. To opt in to a compatible
cloud provider in the future, set `LLM_PROVIDER=openai_compatible`, the
provider's HTTPS `/v1` URL, `LLM_MODEL`, and `LLM_API_KEY`. Use an endpoint
with model listing, chat completions, tool calling and JSON response mode.
Cloud mode sends user questions and tool evidence to that configured
endpoint. No cloud service is configured for this deployment.

Build the frontend and start FastAPI from the repository root.

```sh
npm --prefix frontend run build
.venv/bin/python -B -m uvicorn sc_platform.mvp.api:create_app --factory --env-file .env --host 127.0.0.1 --port 8502
```

For FastAPI in Docker Desktop, use
`http://host.docker.internal:11434/v1` and ensure the container can reach
the host listener. The Ollama instance configured for this Mac binds to
loopback. Container access depends on the host network configuration.
The native FastAPI process uses the loopback URL shown above.

## Browser walkthrough

1. Open [Linvanta](http://127.0.0.1:8502/) and select **AI Analyst**.
2. Select an example question or type one. Click **Send question**.
3. Read the answer, tools used, and the company, currency, snapshot ID and
   extraction time under **Data sources**. **Clear conversation** resets the
   current history.
4. If Windows Ollama is unavailable, check Tailscale and Ollama on Windows,
   then use **Check again**. For local mode, check Ollama on the Mac. A failed
   chat restores the question so it can be retried.

| Question | Expected source and result |
| --- | --- |
| What is the actual stock and stock value for SKU LNV-TEST-SKU-PANEL at Finished Goods - LTC? | Inventory snapshot 3 reports zero Nos and USD 0.00. |
| What is the total inventory value in analytics snapshot 1? | Analytics snapshot 1 reports USD 21,077.10. |
| How is supplier on-time delivery calculated? | KPI definitions explain final completion against the due date and the eligible denominator. |

## API and tool execution

- `GET /api/assistant/status` checks the configured provider for the model.
  Its response includes `ready`, `provider`, `inference_location`, `model`,
  and `message`.
- `POST /api/assistant/chat` accepts `question` and up to four recent
  `history` messages with user or assistant roles. The response includes
  `answer`, `provider`, `model`, `tools_used`, and `sources`.
  Each data source includes its own snapshot ID, extraction timestamp,
  company, currency, and applied filters.

The agent sends the question and JSON schemas to Ollama. For each requested
tool call, the server checks the tool name and validates its arguments.
It executes approved functions directly against the existing read-only data
layer. It returns verified values with fact IDs to the model. A final
model response selects fact IDs, and the server renders the original values.
This keeps numeric answers tied to the tool output.

| Tool | Arguments and data |
| --- | --- |
| `get_inventory_balances` | Optional `sku`, `warehouse`, and successful `snapshot_id`. Uses the ERPNext Inventory service and saved operational inventory. |
| `get_supply_chain_kpis` | Required `category`, optional `company`, `supplier`, `item`, `warehouse`, `date_from`, `date_to`, and `snapshot_id`. Uses the existing analytics engine. |
| `get_kpi_definitions` | Optional `metric` key and `category`. Returns the definition, formula, availability, and limitations from the KPI catalog. |

Categories are procurement, supplier, inventory, warehouse, fulfillment and
financial. Dates use YYYY-MM-DD. Inventory snapshot IDs and analytics snapshot
IDs belong to separate stores. Inventory timestamps refer to successful sync
completion. KPI timestamps refer to analytics extraction.

## Scope and limits

The tool registry allows the three read functions above and the two Phase 6B
read functions below. Tool arguments
cannot specify URLs, queries, files, or commands. The server connects only
to the configured inference endpoint, disables HTTP redirects and proxy
inheritance, and sends a bearer key only in explicitly selected compatible cloud mode.
Tool execution reads existing
snapshots and never initiates ERPNext sync or writes.

The tool loop defaults to three iterations, configurable from one to five,
with up to three calls per iteration and bounded evidence. Broad requests may
omit detail, with a message suggesting a narrower scope. Answers are formatted
as source facts. The model can select incomplete or irrelevant facts or choose
the wrong filter, so check the cited source and use exact identifiers for
specific questions. The frontend sends the two most recent completed exchanges
for context. History is held in the current page session.

Unavailable metrics keep their source limitations. Current Bin values are
snapshot balances, and historical date filters follow the existing KPI rules.
The assistant has no Olist tool, write-back, scheduled actions, or arbitrary
calculation tool. The API follows the current local application's access
model. Additional access controls would be needed for a shared deployment.

## Phase 6B tools and evidence

The original tools accept item, supplier and warehouse names. The server
normalizes identifiers and display names, recognizes aliases such as WIP,
FG and 铝材, and matches whole tokens for partial queries. It offers candidate
identifiers for ambiguous or fuzzy matches. The published data has an item
display name used as the description and no separate long description field.

- `resolve_entity` searches the selected inventory or analytics snapshot by
  entity kind and query. Supplier lookup uses the analytics catalog.
- `get_open_purchase_orders` applies the existing PO scope, terminal-status
  and outstanding-quantity rules. It includes due dates and flags matching
  zero-stock positions in the analytics snapshot. A shortage forecast needs
  demand and confirmed arrival data.

Related calls use a pinned snapshot per source and company for the turn.
An explicitly requested snapshot can differ. In that case, or when tools read
both stores, the response identifies the source of individual facts and warns
about comparing snapshots. Historical snapshots and snapshots at least 24
hours old are flagged. Company and currency differences are flagged separately.
The agent displays monetary facts individually.

The original chat endpoint remains available. The browser uses
`POST /api/assistant/chat/stream`, which emits newline-delimited JSON events for
planning, tool starts and outcomes, and the final answer. A completed answer
includes resolved entities, clarification choices, warnings and a tool trace.
Tool traces appear in the conversation and the evaluation report.

Try `Check aluminum inventory in WIP`, `成品仓的 PANEL 实际库存是多少？`,
or `Check stock for control`. For a multi-step example ask for PANEL stock,
open purchase orders and supplier delivery KPIs. See [the evaluation
guide](AGENT_EVALUATION.md). Historical model benchmark reports are withheld from
the standalone release; they are not evidence of v1 offline AI acceptance.

## Phase 6B.1 supplier and PO evidence

Supplier comparisons now show matching supplier masters in a paginated table.
The final on-time rate uses completed lines with known due dates. First
delivery uses first receipts with known due dates. Reliability includes
matured eligible lines, including eligible open lines. Average lead time uses
calendar days to completion. The table reports each metric's sample size.
Suppliers without eligible observations show unavailable metrics. Ties use
the exact counts, before display rounding. Supplier masters with no matching
orders are counted even when a PO date filter yields no delivery history.

The chat response and final stream event include `sections`. Each section
carries its own `source` and `coverage`. Coverage reports total, returned,
omitted, offset, next offset, and eligibility where applicable. Tool execution
details also include coverage for paged inventory and KPI results. Tool
pagination accepts `offset` and `limit` (default 25, maximum 100). For example,
ask “Use the supplier KPI category to compare final on-time delivery, only
return the first 2 suppliers (limit 2, offset 0).” To request the next page,
use the reported offset with the same filters and snapshot ID.

The PO tool accepts three modes.

- `all` lists outstanding PO lines. It shows actual physical, unreserved and
  projected stock separately, with supplier, due date, warehouse and SKU.
- `zero_stock` includes only lines with a known actual quantity of zero at
  the exact SKU and warehouse. Missing balances and fully reserved positive
  physical stock are distinct cases. Unknown outstanding quantities are
  counted separately.
- `risk` joins open lines, inventory and supplier delivery evidence inside one
  published analytics snapshot. Priority 1 is zero physical stock with an
  outstanding receipt. Priority 2 is an overdue receipt from a supplier tied
  in the lowest observed final on-time group below 100%. Priority 3 is any
  other overdue receipt. Priority 4 is an outstanding receipt from that
  lowest group. Within a priority, earlier known due dates come first.
  Supplier history uses the selected PO date cohort and supplier scope across
  that supplier's items. A line with no matching stock can still be overdue.

Open quantities and delivery status use the displayed cutoff. Bin balances
remain as extracted in the snapshot, including when a historical PO cutoff
is selected. Recommendations are based on observed evidence. Representative
demand and confirmed arrival data would be required to forecast a stockout
date or probability. Separate inventory and analytics requests still retain
their own citations and timing warning.

In Chrome, use the three supplier, zero-stock and broad risk examples in AI
Analyst. The saved lab snapshots show all five suppliers, one zero-stock
PO line and nine ranked exposures. PANEL at Finished Goods has 0 Nos
actual and 16 Nos projected, with 16 Nos outstanding on PO-030, due November
27, 2026. Inspect **Tool execution details** and **Data sources** to verify
the cutoff, result coverage and snapshot.
