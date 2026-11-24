# Linvanta product functionality audit

Audited November 13, 2026 against the running React production build and FastAPI
on port 8502, the local ERPNext lab, and the separate Streamlit starter. The
current checkout already includes the five Phase 5C.3 analytics pages.
The default landing page remains the simulated operations overview.

**Fully functional** means the stated read or simulation workflow produced the
expected result. **Partially functional** means a core workflow worked with a
material coverage or usability gap. **UI only** means the UI presents output
without a corresponding task workflow. **Not implemented** means the capability
is absent. A working simulation remains a simulation. See the [user testing
guide](USER_GUIDE.md) for repeatable steps.

## Page and feature inventory

API paths in the table are relative to the FastAPI host. The five ERPNext
analytics views share `GET /api/erpnext/kpis?dashboard=true`,
`GET /api/erpnext/kpis/definitions`, and
`GET /api/erpnext/kpis/filter-options`. The five Olist views share
`GET /api/olist/filters`.

| Page or feature | Problem and actual controls | Endpoint and source | Classification |
| --- | --- | --- | --- |
| 总览 | Read the simulated daily position. Six cards, demand trends, warehouse and status donuts, supplier spend bars, stock thresholds, follow-up messages, ETA exceptions and open-PO table. Hover charts and read tables. | GET /api/overview · demo SQLite | Fully functional for the demo |
| 供应商 | Inspect three demo suppliers, location, configured lead time, per-SKU displayed purchase prices, on-time sample and overdue-open count. Fixed table. | GET /api/overview · demo SQLite | Fully functional as a read-only demo list. Historical price comparison and drill-down are absent here |
| 库存 | Inspect available snapshot balances, quantities, valuation and reorder policies. Scroll the tables and click 刷新库存 to reread the local cache. Shows source and snapshot metadata. | GET /api/inventory/balances, /api/inventory/reorder-policies, /api/integrations/erpnext/inventory/status · ERPNext inventory SQLite snapshot 3 | Fully functional for reading and refreshing the published snapshot |
| 采购 | Inspect all five demo POs with supplier, SKU, quantities, prices, due date, ETA and status. Fixed table. | GET /api/overview · demo SQLite | Fully functional as a demo tracker. Purchase management and receipt entry are absent |
| 情景模拟 | Compare baseline and disrupted outcomes. Pick SKU, delay or demand event, applicable target and magnitude. Run to get a 14-day comparison, unmet demand, first shortage, cost estimate and suggested actions. | POST /api/scenario · demo SQLite, read-only calculation | Fully functional for simulation. Suggested actions are explanatory text |
| Supply Chain Intelligence → Overview | Assess ERPNext ordered spend, receipts, on-time completion, inventory, overdue and GL status. Shared filters, KPI definitions, six charts and alerts. | Shared KPI GETs · ERPNext analytics DuckDB snapshot 1 | Fully functional as a snapshot overview. Alert follow-up is UI only |
| Supply Chain Intelligence → Procurement | Analyze PO spend, status, outstanding value, receipt price variance and progress. Sort, search and page PO and receipt lines. Toggle price series. | Shared KPI GETs · ERPNext analytics DuckDB | Fully functional for analysis. No document actions |
| Supply Chain Intelligence → Suppliers | Compare supplier spend, order/receipt counts, first and final on-time rates, lead time and price variance. Sort scorecard, select comparison checkboxes, open a supplier, inspect history and milestones, filter to that supplier, close detail. | Shared KPI GETs · ERPNext analytics DuckDB | Partially functional. Delivery and linked-PO price variance work. Market competitiveness and robust risk scoring lack evidence |
| Supply Chain Intelligence → Inventory | Inspect item/warehouse values, actual vs projected by UOM, zero stock, concentration and movement value. Change stock unit, search/sort/page positions, read valuation and reserved quantities. | Shared KPI GETs · ERPNext analytics DuckDB | Partially functional. Current position and movement value work. Turnover/coverage are unavailable and movement quantities are API-only |
| Supply Chain Intelligence → Financial | Compare PO and receipt value with inventory valuation, GL debits/credits and two default-account balances. Search/sort/page GL entries, open a voucher, return to all entries. | Shared KPI GETs · ERPNext analytics DuckDB | Fully functional for the captured GL and balances. No invoices, payment reconciliation or ledger editing |
| E-commerce Analytics → Overview | Assess historical order delivery, freight and reviews. Set combined filters, reset, retry and hover chart. | GET /api/olist/overview · Olist DuckDB in BRL | Fully functional |
| E-commerce Analytics → Delivery Performance | Compare monthly delivery time and on-time rates. Filter by purchase dates, customer state, seller state, status and seller. | GET /api/olist/delivery-performance · Olist DuckDB | Fully functional |
| E-commerce Analytics → Freight Analytics | Compare freight, product value and their ratio over time. Apply shared filters and hover chart points. | GET /api/olist/freight · Olist DuckDB | Fully functional |
| E-commerce Analytics → Seller Performance | Rank associated orders by seller. Search an ID prefix, select a seller, page 25 at a time and use shared filters. Fixed backend ordering. | GET /api/olist/sellers · Olist DuckDB | Fully functional within the order-level attribution model |
| E-commerce Analytics → Geographic Analysis | Compare state-level customer destinations and seller origins. Apply shared filters, hover top-ten charts and inspect state tables. | GET /api/olist/geography · Olist DuckDB | Fully functional. Geographic metrics are grouped state counts |
| Legacy → 总览 | Demo purchase KPIs, Plotly status and supplier charts, overdue table and source radio. | Streamlit Python directly · generated demo or ERPNext REST GET Supplier and Purchase Order | Partially functional. Demo runs, configured ERPNext read returns 403 |
| Legacy → 供应商分析 | Inspect overdue/open rate and amount by supplier in Streamlit dataframe. | Same legacy data paths | Fully functional for demo. Rate describes open orders |
| Legacy → 采购订单 | Filter by status and export filtered CSV. | Same legacy data paths | Fully functional for demo; live path blocked by Supplier access |
| Legacy → AI 分析助手 | Type a question and click 分析. Rule mode summarizes overdue orders, suppliers and amount. Optional remote model consumes aggregates and the question. | Local Python rules and optional configured chat-completions endpoint | Partially functional. Rule mode verified. External model unverified |
| Legacy → 数据口径与限制 | Read formulas and scope. | Streamlit static copy | UI only by design |
| FastAPI /docs, /redoc, /openapi.json | Inspect the API schema. Swagger supports interactive calls, including read-only routes. | FastAPI metadata | Fully functional as API documentation |
| Inventory snapshot publishing, ERPNext analytics ETL, Olist ETL and ERPNext seed/import tools | Administrative CLI workflows outside the React navigation. Snapshot consumers were audited against stored data. Existing tests cover pagination, staging, failed publication, import ordering and resume. | Local Python tools, ERPNext and the four data stores | Fully functional for the reconciled local datasets within prior phase scope. Live publishing/import was outside this audit |

No dummy records were substituted for successful views. Explicit unavailable
messages for turnover, coverage and market price benchmarking are accurate
representations of source coverage.

## Architecture and business logic

- **React and FastAPI.** Sidebar navigation and workspace tabs use component state.
  `/api/overview` serves demo data to the landing, supplier, procurement and
  simulator entry points. Inventory, Olist and ERPNext analytics load their own
  APIs. The server has no application-level account login or role gating for
  these routes in the audited local configuration.
- **Demo SQLite** `data/simulation.sqlite3` contains three suppliers, three
  products, four inventory positions, five POs, two shipments and 90 daily
  demand observations. PO status is derived from received date and due date
  relative to November 1. Safety stock is checked before reorder point. The
  overview sums available units, and a shipment exception uses open orders
  whose ETA exceeds the due date or is already past. Supplier on-time counts
  use received orders and compare receipt day with due day. The displayed
  SKU-price map keeps one value per supplier/SKU and does not represent price
  history. A future received row carrying an ETA could appear in the overview
  exception panel, whose filter checks ETA without explicitly excluding received
  status. The current demo fixture has no such row.
- **Scenario logic.** The engine pools warehouse stock, uses mean daily
  historical demand and open-PO arrivals, and shifts selected arrivals by a
  delay or raises demand by a percentage. Arrivals with past ETA are assumed
  available on day one. Unmet daily demand is counted as lost fulfillment.
  Cost is additional unmet units × lowest known unit price × 25%. A disrupted
  run can end with more stock after earlier demand went unfilled. Results are
  deterministic and scenario requests write no business records.
- **ERPNext inventory SQLite** `data/erpnext_inventory.sqlite3` has
  `sync_runs`, `items`, `warehouses`, `balances` and `reorder_policies`.
  Its three run rows include 19 balance rows across history, 18 in snapshot 3.
  Item/warehouse joins use snapshot keys. The API computes unreserved on-hand
  from actual less reserved stock where both values exist. Projected quantity
  and reserved demand are independent ERPNext values. A cached snapshot can
  be the latest published snapshot while its source data ages. The stale flag
  compares local runs or mismatched metadata and applies no elapsed-time limit.
- **ERPNext analytics DuckDB** `data/erpnext_analytics/erpnext_analytics.duckdb`
  stores 17 snapshot-keyed dimensional and fact tables, three ETL metadata
  tables, a schema version and a latest-snapshot view. PO and receipt headers
  and lines have separate grains. Inventory uses one Bin per SKU–warehouse.
  Stock and GL each have separate ledger-row grains. Procurement uses submitted
  orders and receipts, company-currency base values, and exact PO parent/child
  links. Filtered item/warehouse spend uses matching line net values. Fulfillment
  nets signed stock quantities and finds the final completion after returns.
  Due date uses the line schedule with header fallback. On-time final completion
  excludes open lines, while reliability includes matured open lines. This
  date-filtered view still uses ERP status captured at extraction. Active GL
  entries reconcile by voucher type and name. Bin values remain tied to the
  snapshot when period dates change.
- **Olist DuckDB** `data/olist/processed/olist_analytics.duckdb` stores order,
  item, payment and review facts, customer/seller/product/geography dimensions,
  validation tables and analytical views. Order-based KPIs count an order
  once after filters. Freight sums matching item rows. On-time uses estimated
  calendar date among eligible delivered orders, and average delay counts
  early or on-time as zero. Seller aggregation deduplicates order/seller
  combinations and measures the associated order delivery. State-level
  seller counts can overlap. Payment reconciliation exists as a DuckDB view
  and has no React screen.
- **Legacy Streamlit.** `app.py` uses separate Pandas calculations and a GET
  client limited to the first list page of Supplier and PO. It uses today
  for overdue, header percent-received to estimate unreceived value, and fixed
  yuan labels. The configured integration credential is intended for inventory
  and currently receives 403 on Supplier. The optional model can send the
  user question and aggregates to the configured provider. Only local rules
  were exercised.

See [architecture](ARCHITECTURE.md), [ERPNext analytics schema](ERPNEXT_ANALYTICS.md),
[KPI formulas](KPI_DEFINITIONS.md), and the [Olist data quality report](../data/olist/reports/data_quality_report.md).

## KPI API and frontend coverage

Both requested GET endpoints returned 200. The metrics response reported
Linvanta Test Company, snapshot 1, USD, extraction at 08:00:19 UTC and an as-of
date of November 13, 2026. An unknown company returned 404 and the regression
suite verified inverted dates return 422. All 35 definitions appear in the UI
glossary. A definition in the glossary does not guarantee a dedicated visual.

| Category | Definitions and current display |
| --- | --- |
| Procurement · 8 | Total purchase spend, purchase order count, average purchase order value, outstanding purchase order value, purchase price variance, purchase order fulfillment rate, purchase receipt count, purchase receipt value. All are surfaced across Overview, Procurement, Suppliers and Financial. |
| Supplier · 5 | Supplier on-time delivery rate, average supplier lead time, supplier purchase spend, supplier delivery performance, supplier reliability score. The first four are displayed. The reliability score is returned by the API and described in the glossary, with no score displayed. |
| Inventory · 7 | Total inventory value, actual stock quantity, projected stock quantity, inventory distribution by warehouse, stock value by item, inventory turnover, days of inventory. First five are available. The last two explicitly report unavailable in API and UI. |
| Warehouse · 5 | Inventory value by warehouse, stock distribution, warehouse concentration, zero-stock positions, stock movement summary. Warehouse values, quantities, shares and zero-stock count are visible. The maximum-share metric and movement inbound/outbound quantities have no dedicated value in the UI. |
| Fulfillment · 5 | Outstanding purchase orders, overdue purchase orders, partially received orders, fully received orders, receipt completion rate. Visible across Overview and Procurement. Some of these cohorts overlap, so the three bars in the receipt progress chart should not be added. |
| Financial · 5 | Inventory valuation, Stock In Hand, Stock Received But Not Billed, GL debit/credit reconciliation, voucher-level accounting balance. All are visible on Financial. Filtered accounts can be unavailable and voucher dimensions retain whole vouchers. |

| Reconciliation | Observed value |
| --- | ---: |
| Submitted PO count / ordered value | 30 / USD 43,987.02 |
| Submitted receipt count / value | 24 / USD 26,886.10 |
| Active stock ledger | 33 rows |
| Inventory | 18 positions / USD 21,077.10 |
| Default stock account vs Bin total | USD 0.00 difference |
| GL | 54 entries, 27 balanced vouchers, USD 32,695.10 debits and credits each |
| Fulfillment | 17 fully received, 4 partially received, 13 outstanding and 8 overdue |
| Olist | 99,441 orders, 96,470 eligible deliveries, 89,936 on time, BRL 2,251,909.54 freight |

## Verification results

- `.venv/bin/python -B -m pytest -q` returned **89 passed** with one
  Starlette TestClient deprecation warning. Existing tests use isolated
  fixtures for failure paths and never write to the current ERPNext site.
- `node frontend/tests/intelligence.browser.mjs` passed against the running
  production app. It verified the five analytics pages, their baseline values,
  combined filters and snapshot selection, navigation without extra KPI reads,
  supplier comparisons and detail, table sorting/paging, voucher inspection,
  empty results, retry, and layout checks at 1440, 1280, 768 and 390 px.
- Additional Chrome checks exercised demo chart hover, all three scenario
  modes and request-failure handling, all five Olist views, seller prefix
  validation and exact selection, Next/Previous paging, geographic tables,
  date/state/status filters, reset, empty results, chart tooltip and retry.
  The ERPNext Inventory refresh repeated the balance GET. A transient failure
  retained the previous 18 rows and a retry cleared the error. Dashboard
  checks opened 35 glossary entries, expanded chart data, toggled a series,
  searched PANEL, and verified supplier attribution limits and filter reset
  on workspace exit. Browser failure checks blocked selected requests and
  restored the real endpoints for retries. No successful response was replaced.
- Authenticated ERPNext GET matched all 18 live Bins against snapshot 3,
  including actual, projected and reserved quantities, UOM, valuation rates
  and stock values. PANEL at Finished Goods was zero on-hand and USD 0.00.
  Reorder policies were empty. No synchronization or business writes ran.
- Legacy Streamlit widget tests verified all five tab definitions, demo
  totals, status results of 8/16/24 rows, the rule assistant, 403 on live
  Supplier, and recovery by returning to Demo. Chrome verified tab navigation
  and downloaded a 24-row CSV. Filtered row counts were verified with
  Streamlit AppTest. The external model and
  administrative import and publication were outside live audit coverage.
- SHA-256 comparisons verified all four data stores had identical bytes
  before and after the audit.

## Ranked product gaps

| Priority | Gap | Classification and impact |
| --- | --- | --- |
| 1 | Data source and navigation clarity | Partially functional. The default Overview looks operational but uses simulation. Two supplier, inventory and procurement destinations appear under different parts of the sidebar. Inventory snapshot 3 and analytics snapshot 1 are independent. The interface needs clearer source context where users compare figures. |
| 2 | Follow-up workflows | UI only. Alerts, risk lists and scenario suggestions do not link to a filtered source record or support acknowledgement, assignment, notes or completion. Business write-back, purchasing and stock operations are not implemented in Linvanta. |
| 3 | Access and refresh lifecycle | Partially functional for local use. There is no application login or role enforcement, no UI-triggered ERPNext publishing and no age threshold. The legacy connector is currently blocked by the account's Supplier permissions. |
| 4 | Procurement and supplier depth | Partially functional. The main procurement/supplier tables have no search or drill-down. Analytics supplies that inspection, while receipt-to-PO variance has no external market benchmark. Low sample sizes limit risk claims. Reliability remains API-only. |
| 5 | Inventory history and movement detail | Partially functional. Turnover and days of inventory require representative historical consumption. Movement quantity and maximum concentration exist in the KPI response but lack a dedicated UI readout. Demand forecasts, inventory optimization and automated reorder workflows are not implemented. |
| 6 | Discoverability and state | Partially functional. Tabs lack shareable URL state. Leaving either analytics workspace resets filters, and reopening loads defaults. Most charts expose values by hover or disclosure rather than click-through. Chart axis labels and some fixed tables require horizontal scanning. |
| 7 | Accounting and exports | Partially functional. Snapshot financial reporting covers receipt accruals and GL with voucher detail. Invoices, payments and full accounting reconciliation are not implemented in the modern workspace. CSV export exists in the legacy starter only. |

The audit identifies evidence for the present data and workflows. It does not
certify permissions, browser behavior or performance for a larger deployment.
