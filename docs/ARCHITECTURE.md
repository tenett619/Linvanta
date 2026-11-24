# 当前 MVP 与目标架构

## Phase 7A workspace boundaries

| Workspace | Backend contract | Published data |
| --- | --- | --- |
| ERPNext (optional) | `/api/erpnext/kpis`, `/api/erpnext/inventory/{balances,reorder-policies}`, existing assistant routes | ERPNext analytics DuckDB and ERPNext inventory SQLite cache, under distinct snapshot identities |
| Olist Analytics | `/api/olist/*` | Olist DuckDB, independent historical BRL marketplace data |
| Demo (default) | `/api/demo/overview`, `/api/demo/scenario` | Simulation SQLite fixtures and per-request what-if results |

The frontend requests Demo data only inside Demo. Legacy overview, scenario
and configurable inventory routes remain compatible. The ERPNext workspace
inventory routes never select Demo. They pin policies and additional balance
pages to the first response's snapshot. The cross-source checks warn about
different extraction times and do not join stores. AI Analyst stays in ERPNext
and retains its existing allowlisted ERPNext tools.

The shared `sc_platform.lineage.DataLineage` response carries domain, source,
dataset, classification, timestamps where available, count and its grain.
The `Provenance` component renders it at the workspace or result level.
A published ERPNext snapshot at least 24 hours old is marked stale; an older
explicit selection is historical. The known Linvanta test company is labeled
synthetic but retains its ERPNext source. Olist build IDs derive from published
source-file hashes, and coverage derives from purchase dates. Its aggregation
never feeds operational KPIs. See the [Phase 7A implementation report](PHASE_7A_IMPLEMENTATION_REPORT.md).

## 模拟运营工作台

React 工作台通过 FastAPI 同源 API 请求数据。SQLAlchemy 模型定义库存、供应商、
产品、采购、运输和需求历史。仓储层从 SQLite 读取快照，服务层将快照转换为总览与模拟结果。
数据库首次启动在一个事务内创建表、写入模拟记录并设置 SQLite schema 版本。
外键检查始终开启。新增迁移需要提升 schema 版本并保留旧数据。
原 Streamlit 应用仍使用既有数据和分析模块，可单独启动。

- 总览的运输延误以预计到货晚于承诺交期，或预计日期已过且未收货为准。
- 供应商准时交付只统计已收货订单，并展示样本数。库存预警按仓库与 SKU 计算。
- 模拟按近 30 天需求均值和开放订单的预计到货时间推演。多个仓库合并计算，
  当日缺货计入未履约，后续到货不追溯补发。已过期且无更新 ETA 的开放订单
  在推演中假定最早次日到货。
- 成本仅估算新增未履约件数的加急溢价。建议由规则生成，无需 API 密钥。
- 风险从当前快照派生，模拟按请求计算。本里程碑不保存历史风险事件和模拟结果。
  后续可增加历史存储、部分收货、仓级模拟、预测和优化。

## ERPNext 库存集成

从项目根目录按 [README 的手动同步步骤](../README.md#手动同步-erpnext-库存) 执行。
同步 CLI 加载项目根目录 `.env`，用现有只读 Integration Reader 调用 Frappe REST GET，
读取 Company、Item Group、Warehouse、Item 和 Bin。适配器验证公司、SKU、仓库和单位，
并以 Decimal 读取数量、估值单价和库存金额。实物库存取 `actual_qty`，预留量和预计量分别保留。

同步成功时，库存余额、补货策略和快照状态在一个 SQLite 事务中发布到
`data/erpnext_inventory.sqlite3`（或配置的 `LINVANTA_ERP_INVENTORY_DB`）。
旧快照保留。失败会记录本次尝试，API 仍可读取上一个成功快照并标记陈旧。
React 库存页通过 FastAPI 读取本地快照。「刷新库存」会重新请求 API。
模拟 SQLite 和 Olist DuckDB 使用各自独立的存储。

同步后核对三个 API 的来源 `erpnext`、公司、快照 ID、时间和成功状态。
按 SKU 与仓库逐行核对 ERPNext Bin 的实际、预留和预计数量、估值单价、库存金额及 UOM。
若 ERPNext 没有补货策略，策略接口应返回同一快照 ID 和空列表。

Phase 5B.1 已验证 `Linvanta Test Company` 快照 **3**，同步完成于
**2026-11-13 15:49:08 (UTC+08:00)**。全部 **18** 个库存位置与 ERPNext 一致，
合计 **USD 21,077.10**。PANEL 在 Finished Goods - LTC 的实际库存和金额均为零。
先前两份快照保留，补货策略数为零。

## ERPNext Supply Chain KPI Engine

The KPI API opens the independent ERPNext analytics DuckDB in read-only mode
and selects a published snapshot. Calculations separate header, line, Bin and
ledger grains. Receipt timelines are aggregated per PO item before computing
order and supplier fulfillment. Accounting metrics reconcile active GL at
voucher grain and use company base currency. ERPNext Inventory and Olist retain
their own storage and routes. [KPI definitions and API](KPI_DEFINITIONS.md)

The React Supply Chain Intelligence workspace shares filter state and one
request across its five views. `GET /api/erpnext/kpis/filter-options` lists valid
published snapshots and dimension values. `GET /api/erpnext/kpis?dashboard=true`
adds scoped PO and receipt lines, item and supplier breakdowns, Bin detail,
and GL entries in the same response as the KPI results. Prices, amounts and
quantities remain decimal strings until presentation. Procurement line values
use base net amounts, and the finance table links each GL line to its
whole-voucher balance. Supplier comparisons show sample sizes and use linked
PO prices as the reference. Market competitiveness requires a separate benchmark.

Chart panels show up to ten plotted records and offer the complete series
in their data disclosure. Detail tables sort, search and paginate locally.
Snapshot dates filter flows and fulfillment, while Bin metrics describe the
selected published snapshot. Inventory and account attribution limits remain
visible when a filter cannot apply to those grains.

## 原始目标架构（参考）


## Product boundary

ERPNext is the operational system of record (suppliers, items, purchase orders, receipts, inventory transactions). The AI Supply Chain Platform is an analytics and decision-support layer. Do not fork ERPNext and do not write directly to its MariaDB database.

## Target logical architecture

```text
ERPNext (Frappe REST API / webhooks)
        |
        v
Integration Service (FastAPI)
  - read-only credentials by default
  - pagination, retries, rate limits
  - incremental sync and schema mapping
  - webhook receiver / scheduled polling
        |
        v
Raw + Staging + Analytics Store (PostgreSQL)
  - raw snapshots with source timestamps
  - normalized suppliers, items, PO lines, receipts, stock movements
  - data quality checks and lineage
        |
        +---------------------------+
        |                           |
        v                           v
Analytics / ML                 Optimization Engine
  - supplier KPIs               - OR-Tools
  - demand forecast             - purchase allocation
  - lead-time distribution      - inventory/reorder planning
  - delay-risk model             - vehicle routing
        |                           |
        +-------------+-------------+
                      v
              AI Orchestration Layer
              - LLM tool/function calling
              - retrieval of approved SOPs/contracts
              - deterministic SQL/Python tools
              - explanations with metric provenance
                      |
                      v
              API Gateway / FastAPI
                      |
                      v
              React + TypeScript UI
              - executive dashboard
              - procurement workbench
              - alerts and scenario comparison
              - conversational analyst
```

## Recommended stack by layer

| Layer | Initial choice | Later production option |
|---|---|---|
| ERP source | ERPNext | ERPNext / SAP / Oracle adapters |
| Integration | Python requests client | FastAPI connector service + webhook + scheduler |
| Operational source DB | ERPNext-managed MariaDB | Keep managed by ERPNext |
| Analytics DB | Start in memory for MVP | PostgreSQL + dbt / SQL transformations |
| Analytics | Pandas | Pandas / Polars / SQL |
| Forecasting | Not in MVP | StatsForecast / ML models with backtesting |
| Optimization | Not in MVP | Google OR-Tools |
| LLM | Optional OpenAI-compatible endpoint | Provider abstraction + tool calling + guardrails |
| UI | Streamlit MVP | React + TypeScript |
| Background jobs | None in MVP | Redis + Celery/RQ or scheduler |
| Deployment | Local Mac | Docker Compose for dev; managed cloud for production |

## Initial ERPNext data contract

Read-only DocTypes:

- Supplier: `name`, `supplier_name`, `country`, `supplier_group`, `disabled`
- Purchase Order: `name`, `supplier`, `supplier_name`, `transaction_date`, `schedule_date`, `status`, `grand_total`, `per_received`, `docstatus`

Next ingestion increment:

- Purchase Receipt and Purchase Receipt Item: actual posting date, PO item reference, accepted/rejected quantity.
- Item and Item Group: item identity, UOM, lead-time context.
- Warehouse and Stock Ledger Entry: stock position and stock movements.
- Material Request and Supplier Quotation: demand signals and quote comparisons.

## Core business metrics and definitions

- Open PO: submitted PO with received percentage below 100% and a non-terminal status.
- Overdue open PO: open PO whose header required date is earlier than the current date.
- Unreceived value estimate: PO grand total × (1 − received percentage). This is a proxy, not an accounts-payable balance.
- Supplier overdue rate: overdue open POs / open POs for that supplier. Do not call this historical on-time delivery rate.
- Historical on-time delivery: calculate only after receipt line dates and promised dates are matched at PO-item level.

## AI safety and data controls

1. All quantitative answers must come from deterministic SQL/Python calculations, not model-generated arithmetic.
2. The LLM receives only the minimum context needed; anonymize supplier labels where possible.
3. Default to read-only ERPNext credentials.
4. Never let the LLM directly create, submit, cancel, or modify ERPNext documents.
5. Any future write-back must be a separate approval workflow with role checks, idempotency, audit log, and human confirmation.
6. Keep secrets in environment variables or a secret manager; never commit `.env`.
7. Use TLS for remote ERPNext endpoints and restrict network access.
