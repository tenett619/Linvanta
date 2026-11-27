# Linvanta

**Supply chain planning and procurement intelligence portfolio**

Linvanta shows how a finished-goods forecast becomes a production plan, a list of
materials to buy and a sourcing decision. Its standalone React and FastAPI demo
runs on a fresh, reproducible **synthetic** dataset. It requires a local Python
and Node.js runtime and runs without ERPNext, Docker or an AI service.

![Linvanta Demo dashboard with weekly synthetic demand by SKU](docs/images/dashboard.png)

## What you can demonstrate

| Workspace | Capability | Availability |
| --- | --- | --- |
| Demo | Explore simulated demand, supplier activity, purchase orders and disruption scenarios. Switch between English, Simplified Chinese and Russian. | Standalone |
| Manufacturing MRP | Use frozen demand forecasts to plan production, explode BOMs and calculate weekly component requirements in each stock UOM. | Standalone |
| Inventory Optimization | Inspect safety stock, reorder points, target stock and inventory classifications under explicit service-level assumptions. | Standalone |
| MRP Strategy Integration and Scenario Analysis | Apply inventory policies to MRP and compare demand changes, service levels and delayed confirmed orders. | Standalone previews |
| Procurement Intelligence | Compare historical price and lead-time evidence and inspect indicative sourcing allocations. | Standalone previews |
| RFQ and Quotation Comparison | Create local RFQs, compare current offers, record an award rationale and export Excel. | Standalone, with dedicated SQLite |
| ERPNext Analytics, Inventory Snapshot, Olist Analytics and AI Analyst | Optional interfaces for separate datasets or a configured inference service. | Data and services supplied separately |
| Business execution | Planned orders and sourcing allocations are advisory. Order placement, ERP updates and automatic replenishment are outside the implemented workflow. | Outside demo scope |

The Demo defaults to English, switches in place and remembers the selected
language in the browser. Localization covers the Demo views, charts, tables,
controls and source disclosures. Manufacturing and optional integration
workspaces have their own presentation and are outside complete locale coverage.

## Run the standalone demo

In a fresh clone, use Python 3.11+, Node.js 22.12+ and npm 10+.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-core.txt
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python -B -m uvicorn sc_platform.mvp.api:create_app --factory --host 127.0.0.1 --port 8502
```

Open [Linvanta](http://127.0.0.1:8502/). FastAPI serves the production frontend
and initializes a new local Demo SQLite store on first run. No environment
file is required. Start with **Demo → Dashboard**, then follow the [five-minute
walkthrough](docs/PORTFOLIO_DEMO.md). Use a fresh directory to keep demonstration
startup separate from any existing databases.

## Synthetic demand history

Demo v3 contains 112 days of synthetic component demand for seven SKUs. The
chart defaults to Sunday–Saturday totals. Use **Aggregation** to switch to
daily observations and **Date range** and **Show SKUs** to narrow the chart.
Weekly totals at the edge of a filtered range use the selected dates only.

New Demo databases initialize with v3. Startup preserves existing databases.
To refresh stock v2 demand fixtures, stop Linvanta and run from the project
root:

```sh
.venv/bin/python -B -m sc_platform.mvp.database --refresh
```

The command validates the v2 demand, backs up the entire Demo database beside
`data/simulation.sqlite3`, checks backup integrity, and replaces only
`demand_history` in one transaction. Modified demand and v1 databases are
preserved. Use a separate fresh checkout for v3 in those cases. RFQ uses its
own SQLite file.

## Compare automotive supplier quotations

In **Manufacturing MRP → Procurement Intelligence**, open **RFQ Management &
Quotation Comparison** and select **Load synthetic automotive RFQ**. For 100
Rev B mounting brackets, Supplier A quotes USD 8.50 per part and requires a
150-piece purchase (USD 1,275). Supplier B quotes USD 9.00 per part and offers
exactly 100 (USD 900). Supplier C is excluded for a Rev A drawing. The
comparison shows purchasing commitments under matching commercial terms.
Freight, customs and final delivery remain unverified.

Buyers can revise quotations, review the revision history, record a manual
decision, and export the comparison to Excel. The workspace uses its own
local RFQ SQLite file. Frozen manufacturing forecasts and historical
synthetic procurement evidence remain separate from buyer-entered quotes.
The RFQ interface and Excel export are English-only. Linvanta is a
procurement decision-support prototype for local use with synthetic data.
It lacks user authentication and tenant isolation. Production ERP
execution is outside its scope.
See the [RFQ walkthrough and comparison rules](docs/RFQ_PROCUREMENT.md).

## Verified evaluation evidence

The manufacturing evaluation covers **28,010 synthetic rows in 27 CSVs** over
**104 weeks**, including master data and derived tables. After an initial
78-week training prefix, a 26-week holdout provided 23 complete origins for
four-week cumulative finished-goods forecasts. **Pooled XGBoost achieved 8.07%
WAPE**, compared with 16.56% for the last-observation baseline. The frozen
20-pair replenishment simulation recorded a **19.0% relative reduction** in
demand-positive SKU-week stockouts and **5.11% lower average raw-material
inventory value**, at synthetic unit costs. Exact reproduction of the original
simulation code is unresolved. The frozen evidence and denominators are in the
[model evaluation guide](docs/PORTFOLIO_EVALUATION.md).

The [independent UCI Online Retail II benchmark](research/uci-forecast-benchmark/TECHNICAL_REPORT.md)
evaluated four methods for four-week cumulative **retail unit sales** on 40 UK
SKUs and 26 weekly origins. Moving Average recorded the lowest pooled WAPE,
**45.41%**, and MASE, **0.7397**. The research module has separate
[reproduction instructions](research/uci-forecast-benchmark/README.md) and
publishes its result CSVs and charts. Its scores describe a different target
and dataset from the manufacturing results.

## Explore the portfolio

- [Architecture and data boundaries](docs/PORTFOLIO_ARCHITECTURE.md)
- [Planning and procurement workflow](docs/PORTFOLIO_WORKFLOW.md)
- [Demo scripts and screenshots](docs/PORTFOLIO_DEMO.md)
- [Model evaluation and research methodology](docs/PORTFOLIO_EVALUATION.md)
- [Résumé summary](docs/PORTFOLIO_RESUME.md)

## Verify the project

With the optional developer dependencies installed:

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -B -m pytest tests -q
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

The research module uses its own Python environment and test command.
See [release verification](docs/release/PORTFOLIO_VERIFICATION.md) for the scope,
test outcomes and limits.

## License and data attribution

Original code is distributed under [MIT](LICENSE). Original synthetic data and
tabular evaluation results are covered by [CC BY 4.0](LICENSE-DATA.md).
UCI Online Retail II is attributed to Daqing Chen under its own
[CC BY 4.0 terms](research/uci-forecast-benchmark/DATA_ATTRIBUTION.md).
[Third-party notices](THIRD_PARTY_NOTICES.md) describe dependency and
screenshot attribution.
