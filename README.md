# Linvanta

**Manufacturing demand forecasting, inventory replenishment and procurement decision support.**

Linvanta is a supply chain portfolio project that connects SKU-level forecasts to
production plans, BOM-based material requirements, inventory policies and sourcing
analysis. The independent demo runs locally with FastAPI and React; no ERPNext
server, Docker environment or AI service is required.

**All manufacturing data and reported performance results are SYNTHETIC.** These
are retrospective evaluations and planning previews, not actual company production,
realized enterprise savings or instructions to execute purchases.

## What the project demonstrates

| Supply chain problem | Working capability |
| --- | --- |
| Uncertain finished-goods demand | Compare Moving Average, ETS and XGBoost with a last-observation baseline; use frozen forecasts in planning. |
| Translating demand into components | MPS, forecast consumption, BOM explosion, stock-UOM rounding and weekly material netting. |
| Shortages versus excess stock | Safety stock, reorder points, target inventory, ABC/XYZ classification and inventory health explanations. |
| Planning under disruption | Compare demand stress, service-level assumptions and delayed confirmed purchase orders. |
| Sourcing decisions | Inspect historical supplier prices, final-receipt lead times and indicative allocation alternatives. |
| Explaining recommendations | Source identifiers, cutoff dates, assumptions, quantity breakdowns and calculation evidence. |

Start with **Demo → 总览** for the offline dashboard, then **Manufacturing MRP**
and **Inventory Optimization**. MRP contains the **Inventory Policy Integration**
checkbox, **Scenario Analysis** panel and expandable **Procurement Intelligence**
section. Demand forecasting is an offline pipeline with frozen outputs, not an
interactive training page. The standalone **Demo v2** dashboard uses a separate
synthetic operations snapshot with **112 days** of daily demand, **seven
industrial component SKUs** and **784 SKU-day observations**. A fixed seed makes
the series reproducible. Workdays, weekends, SKU-specific trends, random
variation, short slowdowns and occasional demand spikes shape the simulated
history. View the full date range or the latest 30 days and select individual
SKUs. Dashboard KPIs are derived from the fixture records.

These Demo records are separate from the 28,010-row manufacturing dataset and
its frozen forecasting and replenishment evaluations. Neither dataset measures
live ERPNext operations, actual enterprise performance or realized savings.

## Architecture

```mermaid
flowchart LR
    UI[React 19 / TypeScript / Vite] --> API[FastAPI]
    API --> PLAN[MRP / BOM / Inventory policies / Sourcing rules]
    PLAN --> CSV[Synthetic CSV history and frozen forecasts]
    API --> DEMO[Local Demo SQLite fixtures]
    API --> OPTIONAL[Optional ERPNext and Olist readers / AI Analyst]
    OPTIONAL --> LOCAL[Separately supplied snapshots or model service]
```

- **Frontend:** shared components, charts, responsive table containers and source disclosures.
- **Backend:** deterministic Python planning and procurement services; preview requests do not create business documents.
- **Manufacturing source:** `data/manufacturing_synthetic/v1/`, verified against its SHA-256 manifest.
- **Forecast evidence:** `data/manufacturing_synthetic/evaluation/results_v1/`.
- **Demo source:** a new local `data/simulation.sqlite3` initialized from source fixtures on normal startup.
- **Optional integrations:** ERPNext manufacturing/procurement extracts and independent Olist e-commerce history remain separate domains. Their databases and credentials are not distributed. Navigation is retained; missing data is disclosed rather than replaced with Demo records.

AI Analyst is an optional model-dependent workspace, not part of the accepted
offline portfolio workflow. This release does not claim verified AI inference or
live ERPNext synchronization. Model requests remain on the backend.

## Verified synthetic evaluation results

The dataset contains **28,010 rows across 27 CSVs**, covering **104 weeks**
(2024-11-18–2026-11-15): 10 finished goods, 30 raw materials, five suppliers,
two warehouses and 10 BOMs. Rows include master data, transactions and derived
analytical tables; they are not 28,010 independent business transactions.

Forecasting uses an initial **78-week training prefix**, expanding weekly over a
**26-week holdout**. There are 26 one-week origins and 23 complete four-week
origins. Finished-demand WAPE measures four-week cumulative quantities across
10 SKUs: `sum(abs(forecast - actual)) / sum(actual)`.

| Model | Four-week cumulative demand WAPE |
| --- | ---: |
| Last observation | 16.56% |
| Moving Average | 9.15% |
| ETS | 9.53% |
| XGBoost, individual SKU models | 8.50% |
| **XGBoost, pooled** | **8.07%** |

The supported pooled result is **8.07294%**, not the unsupported historical
resume figure of 8.7%. Demand, fulfillment and material-consumption targets are
evaluated separately. The aggregate winner is not the best model for every SKU.

The frozen replenishment study compares an eight-week trailing-consumption
baseline with BOM-exploded demand forecasts in **20 paired experiments**
(40 policy runs, 30 raw materials, 26 weeks). Both policies share initial stock,
pending receipts, safety-stock rules and paired supplier-delay draws on the same
synthetic demand trace:

| Historical simulation measure | Baseline | Forecast-driven | Change |
| --- | ---: | ---: | ---: |
| Demand-positive SKU-week stockout rate | 4.63095% | 3.75000% | **19.0% relative reduction**, 0.88095 percentage points |
| Average raw-material inventory value, synthetic USD | 349,724.47 | 331,849.19 | **5.11% reduction** |

Inventory value uses weekly pre-/post-demand mean stock at synthetic unit costs.
It is not holding cost, cash savings or a measured customer-service improvement.
The historical `replenishment.py` digest differs from the refactored current file.
Frozen CSV hashes match; all 50 fixed-dataset BOM coefficient conversions were
regression checked previously. Exact end-to-end reproduction of the historical
simulation program is **not established**. The chart HTML is withheld from the
publication list pending bundled third-party notice review; its original checksum
remains in the unmodified historical manifest. CSV evidence remains included.

[Model comparison](data/manufacturing_synthetic/evaluation/MODEL_COMPARISON.md) ·
[Evaluation protocol](data/manufacturing_synthetic/evaluation/TECHNICAL.md) ·
[Dataset dictionary](data/manufacturing_synthetic/DATA_DICTIONARY.md)

## Quick start: standalone planning demo

Use a **fresh clone/directory** so startup creates a new Demo store. Python 3.11+,
Node.js >=22.12.0 and npm >=10 are required. Do not copy private `.env` files or
existing databases into the demo. No configuration file is needed. Run from the
repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-core.txt
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python -B -m uvicorn sc_platform.mvp.api:create_app --factory --host 127.0.0.1 --port 8502
```

Open [Linvanta](http://127.0.0.1:8502/) or [API documentation](http://127.0.0.1:8502/docs).
FastAPI serves the production frontend. Normal startup initializes/migrates the
Demo SQLite store; it does not import ERPNext data. Do not use this command to
validate protected developer databases. `--lifespan off` skips initialization and
requires an already prepared Demo store. Core dependencies do not include DuckDB,
model training or Streamlit. The Vite dev server has no built-in API proxy, so the
production-build-plus-FastAPI command is the complete demo path.

### Refresh the standalone Demo fixtures

Fresh installs seed version 2 automatically. Startup leaves an existing version 1
Demo database unchanged. To adopt the new synthetic history, stop Linvanta processes
using the Demo database, then run from the repository root:

```sh
.venv/bin/python -B -m sc_platform.mvp.database --refresh
```

The command targets only `data/simulation.sqlite3`. It checks the fixture schema,
takes a timestamped SQLite backup alongside the database, validates the backup,
then replaces the fixture records in one transaction. A failed update rolls back
and retains the valid backup. A second run on version 2 is a no-op. Restart
Linvanta to use the new data. The backup can contain any local edits to the
previous Demo and should remain local. To restore it, stop Linvanta and use the
SQLite backup API with the printed backup path as the source and
`data/simulation.sqlite3` as the destination.

Demo inventory thresholds are warehouse operating buffers. Supplier lead times
are indicative procurement lead times. ETA exceptions and overdue orders share
one follow-up entry per PO. Scenario simulations still use a trailing 30-day
average and aggregate each SKU across warehouses.

### Five-minute manufacturing walkthrough

1. Review **Demo → 总览** and its SYNTHETIC source label.
2. Open **Manufacturing MRP**: planning date **2026-05-18**, horizon **4 weeks**,
   forecast **XGBoost pooled**, all finished products. Explicitly enable the
   overdue Work Order completion assumption and calculate the preview.
3. Check **591 Nos** planned production and baseline purchases of **27.373 Kg,
   332.069 Meter and 1,758 Nos**. These quantities have different UOMs and must not
   be added into one total.
4. Enable **Inventory Policy Integration** with the reference 95% service
   assumption; expected purchases are **216.479 Kg, 1,391.582 Meter and 5,568 Nos**.
5. Compare scenarios, then expand **Procurement Intelligence**, evaluate the
   evidence, choose a material and inspect historical price/lead-time sources.
   Scenario selection does not automatically transfer into sourcing calculations.
6. Open **Inventory Optimization** to inspect safety stock, ROP, inventory health
   and explanatory panels. Service levels are assumptions, not achieved guarantees.

## Screenshots

The Dashboard image shows Demo v2 with all seven demand series selected. The
manufacturing images preserve their original synthetic acceptance context.

| View | Screenshot |
| --- | --- |
| Offline Demo Dashboard | [Dashboard](docs/images/dashboard.png) |
| Baseline MRP and material requirements | [Manufacturing MRP](docs/images/manufacturing-mrp.png) |
| Inventory policy calculation evidence | [Inventory Optimization](docs/images/inventory-optimization.png) |
| Scenario assumptions and comparison | [Scenario Analysis](docs/images/scenario-analysis.png) |
| Historical sourcing evidence and indicative allocation | [Procurement Intelligence](docs/images/procurement-intelligence.png) |

![Demo v2 dashboard showing synthetic demand history for seven SKUs](docs/images/dashboard.png)

The scenario image includes an availability/assumptions disclosure, not an
application error. Procurement images intentionally retain UNVERIFIED/UNAVAILABLE
labels for strategies lacking operational evidence. Screenshots are historical
acceptance captures, not proof of a live ERPNext or AI service.

## Tests and validation scope

```sh
# Optional developer profile; not required to run the demo.
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -B -m pytest -q
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

The protected backend acceptance previously recorded **296 passed, one skipped,
two deselected**; generator-mutation checks were excluded and optional model tests
needed unavailable dependencies. Desktop UI acceptance recorded **32 assertions**,
zero JavaScript exceptions and zero transport failures. Reference MRP/integrated
values matched API results. The scoped responsive fix was checked at 375, 768,
1024 and 1440px; it is not exhaustive mobile acceptance for every workspace.
Those are historical results, not a new full-suite run in this release-preparation
phase. Current targeted first-run checks are recorded in the
[release preparation report](docs/release/RELEASE_PREPARATION.md).

Frontend test commands use existing Node tests; optional browser and model-fitting
tests have separate prerequisites. Python dependency profiles are bounded
requirements, not a complete transitive lockfile. See
[optional evaluation dependencies](data/manufacturing_synthetic/evaluation/requirements.txt).

## Known limitations

- Retrospective synthetic results do not establish real-world forecasting accuracy,
  industrial savings or historical point-in-time publication of forecast artifacts.
- Replenishment simulations use exogenous material withdrawals; production/service
  feedback is outside the model. The original full historical runner is not recovered.
- Supplier history has one observed source per raw material. Current quotes, supplier
  approvals, MOQ, capacity and quality evidence are missing; sourcing is indicative.
- ERPNext/Olist datasets and model services are optional and not included or verified
  as live services for this release. Their missing-data/error states are intentional.
- Some UI labels remain Chinese. Long tables scroll horizontally; technical quantities
  need interpretation. The existing production bundle-size advisory remains.
- Local loopback demonstration only: no internet-facing authentication/hardening,
  transaction execution or supported Docker deployment is provided.

## Publication and licensing

[Explicit publication list](docs/release/PUBLICATION_FILES.txt) ·
[Excluded files](docs/release/EXCLUDED_FILES.tsv) ·
[License and third-party review](docs/release/THIRD_PARTY_AND_LICENSE_REVIEW.md)

Copyright © 2026 **Linus Wang**. Original source code and associated documentation
are licensed under the [MIT License](LICENSE). Original synthetic datasets and
tabular evaluation results are licensed under [CC BY 4.0](LICENSE-DATA.md), with
scope and attribution stated separately. Third-party materials retain their own
licenses; see [third-party and screenshot notices](THIRD_PARTY_NOTICES.md).

The five selected screenshots are approved for public display in this GitHub
repository; no additional general image-reuse license is implied. Original Olist
CSV data and derived databases, ERPNext snapshots, credentials, backups and runtime
files remain excluded. Olist attribution is preserved in
[data/olist/README.md](data/olist/README.md); the project licenses do not relicense
that third-party dataset. Licensing and public-display approval do not authorize
Git staging, commit, push or public-repository creation; those await separate approval.
