# Phase 7A implementation report

## Architecture and workspace mapping

The React application opens the ERPNext workspace. The workspace selector
independently mounts ERPNext, Olist Analytics or Demo. Navigation into Demo
loads its overview on demand. The operational dashboard reuses the existing
ERPNext KPI engine and views. Olist continues to use its own read-only SQL
adapter. No repository or query joins the business domains.

| Workspace | FastAPI routes | Published data |
| --- | --- | --- |
| ERPNext overview, procurement, suppliers, inventory intelligence and finance | `GET /api/erpnext/kpis?dashboard=true`, `/api/erpnext/kpis/definitions`, `/api/erpnext/kpis/filter-options` | `data/erpnext_analytics/erpnext_analytics.duckdb`; PO and receipt headers/lines, inventory positions, stock/GL ledgers and dimensions |
| ERPNext Inventory Snapshot | `GET /api/erpnext/inventory/{balances,reorder-policies}`, existing sync-status GET | `data/erpnext_inventory.sqlite3`; published runs, balances, item and warehouse masters, reorder policies |
| ERPNext AI Analyst | Existing `/api/assistant/{status,chat,chat/stream}` routes | Existing backend allowlist of ERPNext operational cache and analytics tools, with independent source citations. Windows Ollama handles inference. |
| Olist Analytics | Existing `GET /api/olist/*` | `data/olist/processed/olist_analytics.duckdb`; order, item, review and dimensional records scoped to Olist |
| Demo overview and simulator | `GET /api/demo/overview`, `POST /api/demo/scenario` | `data/simulation.sqlite3`; all legacy demo fixtures, including synthetic demand and read-only scenario inputs |

The legacy Demo API URLs and configurable inventory endpoints remain
available. The ERPNext workspace inventory endpoints always select ERPNext,
even when the legacy inventory configuration selects Demo. The browser pins
subsequent balance pages and reorder policies to the first successful balance
response's company and snapshot. It warns when separate sync status arrives
for a different snapshot. Analytics and operational cache IDs remain separate.
No model or agent tool configuration changed.

## Provenance and quality

`sc_platform/lineage.py` defines a reusable response contract for source,
domain, database, classification, snapshot or build ID, extraction time,
history coverage and basis, count and grain, and freshness. The frontend
renders these values in a shared component. It labels the known
**Linvanta Test Company** synthetic while identifying its data as ERPNext
output. ERPNext age is measured from extraction, and a snapshot at least 24
hours old displays as stale. The Olist build ID is derived from the published
source-file hashes. Olist has no stored extraction timestamp in the database,
so the application displays the observed purchase-date range.

ERPNext checks required values, duplicate PO and position keys, PO date types,
and stock UOM agreement against the item master. The availability section
reports gaps in sales/consumption history and missing shipment event coverage.
UI filter options and metrics display a warning if they come from different
analytics snapshots. The Inventory Snapshot page validates required fields
and position keys on the first returned page and refuses to combine different
snapshots. The Agent retains its existing independent snapshot checks.

Olist overview validates missing order timestamps, duplicate order keys,
unobserved months and delivery KPI exclusions in the selected cohort. Its
monthly order trend uses purchase timestamps. Gaps are displayed without
inventing zero-demand observations. The status chart counts order rows;
category analysis counts item rows and also exposes distinct associated
orders per category. Unknown categories remain visible. The browser refuses
to combine Olist results and options with different source-file identities.

## Verified outcomes

| Check | Observed result |
| --- | --- |
| ERPNext operations | Analytics snapshot 1, 30 published POs, five suppliers, USD 43,987.02 ordered spend and USD 21,077.10 inventory value. Audited PO and position key, missing-value, date-type and stock-UOM checks returned zero findings. |
| ERPNext inventory | Cache snapshot 3, 18 positions and zero reorder policies. Policies read with the pinned snapshot ID. |
| Olist | 1,550,922 source rows and 99,441 recorded orders. Monthly counts reconcile to 99,441; the delivered filter reconciles to 96,478. Category item counts sum to 112,650. November 2016 is a gap; eight delivered orders are outside the on-time denominator. Purchase coverage 2016-09-04 through 2018-10-17. |
| Demo | 107 fixture rows, including 90 synthetic demand points for 2026-10-02 through 2026-10-31. Simulator still runs from its existing fixtures. |
| Windows Ollama | FastAPI reported ready, `ollama`, `tailnet`, and `qwen3.5:9b`. One actual Agent request used `get_inventory_balances` and cited inventory snapshot 3, returning **0 Nos** for PANEL at Finished Goods. |
| Backend tests | ` .venv/bin/python -B -m pytest -q ` ran 130 tests and passed. One existing TestClient deprecation warning. |
| TypeScript and production build | `npm --prefix frontend run build` passed `tsc --noEmit` and Vite. Vite emitted its existing warning about a bundle exceeding 500 kB. |
| Chrome | `node frontend/tests/intelligence.browser.mjs` passed. Verified the default ERPNext overview, unavailable demand, all five analytics pages at 1440/1280/768/390 px, snapshot filters, errors and retry, tables and supplier comparison, Olist modules, ERPNext inventory pinning, and Demo simulator. Fetch tracing confirmed ERPNext and Olist did not request Demo endpoints. |
| Data protection | All four protected SHA-256 checksums matched. No production sync, reseed, ERPNext writes, model configuration changes, Git commits or pushes. |

## Remaining limits

- Representative ERPNext historical demand and forecasting remain unavailable.
  The published lab only has three material issues on one day. Future work
  needs approved sales or production history and reconciliation before
  enabling either feature.
- ERPNext in-transit shipment counts and confirmed ETAs are unavailable with
  the current schema. The old simulation still models them in Demo.
- The existing FastAPI startup checks the legacy Demo schema for backwards
  compatibility. Operational requests neither load Demo fixtures nor use
  Demo for fallback. This phase did not split deployments or migrate schemas.
- The Olist order-volume chart describes observed marketplace orders under
  selected filters. It has sparse edge months and does not estimate demand
  for the ERPNext company.
