# ERPNext Analytics Data Layer

Phase 5C.1 publishes read-only ERPNext manufacturing and procurement test data
for Linvanta Test Company in USD. Olist is a separate historical Brazilian
e-commerce dataset in BRL. Financial values from these datasets must be
analyzed separately.

## Build or rebuild

Run from the repository root with the existing local ERPNext site running:

```sh
.venv/bin/python -m pip install -r data/olist/requirements.txt
.venv/bin/python -B -m sc_platform.erpnext_analytics.etl --verify-lab
```

The requirements file supplies the DuckDB version already used in the project.
The command loads the existing root `.env` with python-dotenv. Set the source
using `ERPNEXT_BASE_URL` and `LINVANTA_ERPNEXT_COMPANY`. Authentication uses
the dedicated Audit Reader's `LNV_ERP_AUDIT_USER`, `LNV_ERP_AUDIT_API_KEY`, and
`LNV_ERP_AUDIT_API_SECRET`. The CLI verifies the authenticated identity.
Use `--verify-lab` for the frozen Phase 5B test dataset. Omit it for a company
with a different baseline that uses the same supported document types.

The destination is `data/erpnext_analytics/erpnext_analytics.duckdb`, which is
Git-ignored. The CLI repeats the full GET extraction on each invocation.
Identical normalized data reuses the previous snapshot ID. A changed, validated
dataset appends a new snapshot in one transaction. Prior snapshots remain
queryable by ID. A failed or interrupted run leaves the previous successful
snapshot available. Rerun from the start after resolving the reported issue.
A 403 identifies the failed DocType and operation. Resolve access separately
before rerunning. The ETL performs no permission changes.

## Extraction and quality gates

The extractor reuses the inventory connector's GET-only Frappe client and REST
resource endpoints. Each paginated name/modified listing is checked against
Frappe's permission-aware count endpoint. Names must be unique across pages.
The extractor retrieves the full parent document and checks its modification
timestamp against the listing. It then repeats all counts and manifests to
detect concurrent changes before publication. These checks cover records
visible to the Audit Reader. ERPNext REST does not provide a cross-DocType
transaction snapshot, so run during a quiet period when possible.

Warehouse, Account and transactional records are scoped by company. UOM and
group masters are shared. Items and Suppliers are shared unless their explicit
allowed-company rows exclude the target. The extracted and loaded counts
record any difference. Child rows come from the original parent `items`
collection. The ETL preserves `docstatus` and cancellation flags. Reconciliation
uses active ledger rows. The supported stock vouchers are Purchase Receipt and
Stock Entry. GL vouchers must resolve to an extracted transaction type. An
unsupported voucher or a missing relationship blocks publication, so companies
using invoices, opening journals or other stock voucher types may require a
wider extract.

## Schema and data dictionary

All 17 data tables use the key `(snapshot_id, name)`. The source document or
child-row name is kept verbatim. Every row retains `docstatus`, `creation` and
`modified`. Source timestamps preserve ERPNext site-local time and microseconds.
ETL timestamps are UTC. The schema uses `DECIMAL(24,9)` for quantities, amounts
and rates. Values outside its precision are rejected before loading. Empty
optional values become SQL NULL. The schema definition is in
[`schema.py`](../sc_platform/erpnext_analytics/schema.py).

| Table | Grain | Key analytical fields | Snapshot 1 rows |
| --- | --- | --- | ---: |
| `dim_company` | Company | Default currency, valuation method and posting accounts | 1 |
| `dim_supplier` | Supplier | Name, group, currency, type, disabled | 5 |
| `dim_item` | Item | SKU, group, stock UOM, lead time, safety stock | 15 |
| `dim_item_group` | Item Group | Group name and parent | 6 |
| `dim_supplier_group` | Supplier Group | Group name and parent | 8 |
| `dim_warehouse` | Warehouse | Company, hierarchy, status, inventory account | 5 |
| `dim_account` | Account | Company, account currency, hierarchy, account and report type | 97 |
| `dim_uom` | UOM | Name and whole-unit restriction | 239 |
| `fact_purchase_orders` | PO header | Supplier, transaction and schedule dates, status, receipt progress, totals and currency | 30 |
| `fact_purchase_order_items` | PO child | Parent, SKU, scheduled date, order and received quantity, UOM, rates and amounts | 30 |
| `fact_purchase_receipts` | Receipt header | Supplier, posting timestamp, return flag, totals and currency | 24 |
| `fact_purchase_receipt_items` | Receipt child | Parent, PO header/child references, received and rejected quantity, UOM, rates and valuation | 24 |
| `fact_stock_entries` | Stock Entry header | Posting timestamp, movement type and incoming/outgoing values | 6 |
| `fact_stock_entry_items` | Stock Entry child | Item, source/target warehouse, transfer quantity, basic and valuation rates | 6 |
| `fact_stock_ledger_entries` | Stock Ledger Entry | Voucher and child reference, quantity delta and balance, incoming/outgoing rates, FIFO queue and value delta | 33 |
| `fact_inventory_snapshots` | Bin per SKU–warehouse | Actual, reserved and projected quantities, valuation rate, stock value and UOM | 18 |
| `fact_gl_entries` | GL Entry | Voucher, posting date, account and currencies, debit/credit in base, account and transaction currency | 54 |

`etl_runs` has one row per published snapshot with source site, company, extraction
start/end, duration and content SHA-256. `source_record_counts` stores extracted
and loaded counts per DocType. `data_quality_results` stores the published
validation results. `latest_snapshots` points to the current successful snapshot
for each source and company. Older IDs remain available for historical queries.
Use `DESCRIBE table_name` in DuckDB for the full column list and types.

```mermaid
erDiagram
    ETL_RUNS ||--o{ SOURCE_RECORD_COUNTS : records
    ETL_RUNS ||--o{ DATA_QUALITY_RESULTS : records
    DIM_COMPANY ||--o{ FACT_PURCHASE_ORDERS : owns
    DIM_SUPPLIER ||--o{ FACT_PURCHASE_ORDERS : supplies
    FACT_PURCHASE_ORDERS ||--o{ FACT_PURCHASE_ORDER_ITEMS : contains
    FACT_PURCHASE_RECEIPTS ||--o{ FACT_PURCHASE_RECEIPT_ITEMS : contains
    FACT_PURCHASE_ORDER_ITEMS |o--o{ FACT_PURCHASE_RECEIPT_ITEMS : fulfills
    FACT_STOCK_ENTRIES ||--o{ FACT_STOCK_ENTRY_ITEMS : contains
    FACT_STOCK_ENTRY_ITEMS |o--o{ FACT_STOCK_LEDGER_ENTRIES : posts
    FACT_PURCHASE_RECEIPT_ITEMS |o--o{ FACT_STOCK_LEDGER_ENTRIES : posts
    DIM_ITEM ||--o{ FACT_INVENTORY_SNAPSHOTS : identifies
    DIM_WAREHOUSE ||--o{ FACT_INVENTORY_SNAPSHOTS : holds
    DIM_ACCOUNT ||--o{ FACT_GL_ENTRIES : posts
```

Ledger references are polymorphic. Join by snapshot ID, voucher type and voucher
number, and by child row for stock ledger detail. Join PO and receipt headers on
their own child relationship, or receipts to orders by `purchase_order_item`.
Aggregate each many-side independently before combining it with another fact.
For example, aggregate receipt rows to PO-item grain before comparing fulfillment
with ordered quantity. Sum `base_grand_total` from purchase headers at header
grain. `qty` uses transaction UOM while `stock_qty` uses stock UOM.
`actual_qty` on a Bin is physical on-hand; `projected_qty` includes plans and
open movements. Use `stock_value` for company-currency inventory valuation.
Use source `docstatus = 1` for submitted procurement activity and
`is_cancelled = 0` for active ledger rows.

## Phase 5C.1 data quality report

Snapshot **1** extracted at **2026-11-13 08:00:19 UTC** in **1.947 seconds**.
The second full GET extraction ran in **1.731 seconds** and reused snapshot 1.
All scoped source counts matched the paginated records. All 24 receipt lines
resolved to the correct PO and child. There were no permission gaps or
validation failures in the published run.

- The 30 PO headers total **USD 43,987.02** and 24 receipt headers total
  **USD 26,886.10** in base currency.
- All **33 stock-ledger rows** and **18 Bins** matched Stage 3 by identity and
  value. Final stock value was **USD 21,077.10**. PANEL at Finished Goods - LTC
  held **0 units and USD 0.00**.
- All **54 GL rows** matched Stage 3. The **27 posted vouchers** with GL each
  balanced. Total debit and credit were both **USD 32,695.10**. The three
  same-account transfers retained both stock legs and had no GL rows.
- SHA-256 checks verified the demo SQLite, ERPNext inventory SQLite and Olist
  DuckDB were unchanged. The backend suite and the Vite production build passed.
