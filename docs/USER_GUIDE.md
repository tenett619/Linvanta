# Linvanta user guide

This guide follows the current React navigation in `frontend/src/main.tsx`.
Phase 1 checked source code and existing evidence only: no browser, external
service, application build or new regression run was performed. The interactions
below are demonstrations to perform, not a claim of fresh browser verification.
Historical ERPNext/Olist figures are reference values from earlier local audits;
verify the selected snapshot and filters before comparing them.

## Open the application and choose a data domain

Follow the [README quick start](../README.md#quick-start-standalone-planning-demo),
then open [Linvanta](http://127.0.0.1:8502/). The sidebar has five workspaces:

| Sidebar label | What it contains | Data needed |
| --- | --- | --- |
| **ERPNext** (optional) | **Overview**, **Procurement**, **Suppliers**, **Inventory**, **Financial**, **Inventory Snapshot**, **AI Analyst** | Authorized cached ERPNext test-company data; AI also needs the configured model service. |
| **Manufacturing MRP** | MRP preview, **Inventory Policy Integration**, **Scenario Analysis**, collapsed **Procurement Intelligence · supplier evaluation and MRP sourcing** | Frozen SYNTHETIC manufacturing CSVs and published forecasts. |
| **Inventory Optimization** | Standalone inventory policies, health table and ABC/XYZ | Same independent SYNTHETIC manufacturing dataset. |
| **Olist Analytics** | Five independent e-commerce views | Local historical Olist DuckDB, optional DuckDB dependency. |
| **Demo** (default) | **总览**, **供应商**, **采购**, **情景模拟** | Demo SQLite fixtures. |

A fresh clone opens the offline **Demo → 总览** dashboard. Select
**Manufacturing MRP** or **Inventory Optimization** for manufacturing planning.
ERPNext/Olist databases are not included, so their optional workspaces may
report unavailable data. Do not substitute
Demo fixtures for missing ERPNext data. Snapshot IDs from inventory and analytics
are independent, even when their values happen to match.

## Installation profiles and scripts

For a new standalone React/manufacturing setup, use
`requirements-core.txt` from the [README quick start](../README.md#quick-start-standalone-planning-demo).
It declares FastAPI, Pydantic 2 and Uvicorn plus the existing runtime services.
The original `requirements.txt` remains the compatibility profile including the
legacy Streamlit runtime. Backend regression tests use `requirements-dev.txt`;
DuckDB analytics use `data/olist/requirements.txt`. Model fitting has its separate
`evaluation/requirements.txt` profile and is not required to display frozen forecasts.
No package installation or clean-machine reproduction was verified in Phase 3.

Frontend engines declare Node.js >=22.12.0 and npm >=10, with npm 11.20.0 recorded
as the package-manager reference. From the repository root:

```sh
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

These are later verification commands, not commands executed in Phase 3. The test
script uses the existing Node tests and excludes `intelligence.browser.mjs`.
Serve the production build with the README FastAPI command on port 8502.
`npm --prefix frontend run dev` and `npm --prefix frontend run preview` are Vite
asset tools only: no `/api` proxy is configured, so they are not the full demo path.

Core manufacturing previews need neither Windows AI nor ERPNext online access nor
original developer databases. Cached ERPNext views need authorized snapshots;
**AI Analyst reasoning additionally needs the configured model service**. No Docker
deployment is supported for v1.0. The new `.dockerignore` is context protection,
not a working container deployment or a publication approval.

## Recommended first demonstration

1. Start in **Manufacturing MRP**. Explain the SYNTHETIC banner, planning date and
   frozen forecast source before calculating.
2. Compare baseline MRP with **Inventory Policy Integration** at the same date.
3. Use **Scenario Analysis** to inspect demand, reserve and delivery-delay effects.
4. Expand **Procurement Intelligence · supplier evaluation and MRP sourcing**;
   explain the evidence and unverified sourcing constraints.
5. Visit **Inventory Optimization**, explicitly aligning its date if comparing it
   with MRP. Its default is 2026-11-09, while MRP defaults to 2026-05-18.
6. If authorized snapshots are present, visit **ERPNext → Overview**, **Suppliers**,
   **Inventory Snapshot** and **Financial**. Show timestamps and currency first.
7. Optionally demonstrate **ERPNext → AI Analyst** with the configured model.
   Finish with independent **Olist Analytics** or the explicitly synthetic **Demo**.

## Manufacturing MRP and demand forecasting

Open **Manufacturing MRP**. The heading is **Manufacturing MRP Preview**.
There is no separate Demand Forecasting page or training button. **Published
forecast** selects existing outputs from Moving Average, ETS, XGBoost individual,
XGBoost pooled or Last observation. View the offline
[model comparison](../data/manufacturing_synthetic/evaluation/MODEL_COMPARISON.md)
and [forecast predictions](../data/manufacturing_synthetic/evaluation/results_v1/actual_vs_predicted.csv)
for actual-versus-predicted evidence. The bundled historical chart HTML is withheld
from the public file list pending vendor-notice review; it is not a new app tab.

1. Set **Start Monday** to `2026-05-18`, **Weekly horizon** to **4 weeks**,
   **Demand policy** to **Orders consume forecast**, and **Published forecast**
   to **XGBoost pooled**. Leave finished products unselected to include all ten.
2. Review the explicit assumption **Assume overdue open Work Orders complete in
   the first planning week**. For this historical demonstration, enable it; the
   calculation intentionally rejects overdue open jobs without that assumption.
   This does not reschedule any ERPNext records.
3. Leave optional allocated stock/manual safety floors blank and
   **Inventory Policy Integration** disabled. Click **Calculate MRP preview**.
4. Inspect **Demand and production**, **Weekly material requirements** and
   **Procurement recommendations**. The evidence explains confirmed bookings,
   forecast consumption, BOM components, free stock, firm supply and planned supply.
   Use component/week/shortage filters, the result view controls and **Explain**.
5. Read **Planning assumptions and exceptions**. Planned receipts are conditional;
   **firm-only balance** excludes proposed purchases. A past release date remains
   overdue instead of being silently made feasible.

The existing May 18 four-week regression example, with the above overdue-WO
assumption, produces **591 Nos** planned production and baseline purchases of
**27.373 Kg, 332.069 Meter and 1,758 Nos**. Never add those units into a single
quantity. Results at a different date, product scope or assumption should differ.

Forecasts are frozen retrospective backtests, not proof of forecasts published at
that historical date. Four-week totals are spread uniformly by week in the planning
preview. Near the dataset end, fewer complete four-week origins are available.
Booked demand, delivered fulfillment and manufacturing consumption remain separate.
No new models are fitted by this page.

## MRP policy integration

Enable **Inventory Policy Integration** in the same MRP form. Review **Policy
service level**, history and variability controls; enabling integration clears the
manual floor. Click **Calculate MRP preview** again.

Use **MRP result view** to compare the baseline and safety-stock-adjusted results.
At the same May 18 setup, the recorded integrated purchases are **216.479 Kg,
1,391.582 Meter and 5,568 Nos**. The increases are **189.106 Kg, 1,059.513 Meter
and 3,810 Nos**. These represent proposed reserve replenishment, not executed POs.
The integration uses safety stock in time-phased netting; standalone reorder/target
suggestions are not added on top a second time. Missing policy evidence is flagged.

## Scenario Analysis

This section is inside **Manufacturing MRP**, not a sidebar entry. It uses the
planning inputs above, including the explicit overdue-WO assumption. Clear manual
safety floors. Keep **Scenario mode → Historical / synthetic**; Operational mode
has no compatible source adapter and should report unavailable.

1. Review the three scenario names, service levels, demand stress and confirmed
   PO delay values. Empty supplier/component selectors mean all eligible records;
   entered IDs are exact and the two selectors intersect.
2. Click **Compare scenarios and sensitivity**. It calculates independent previews;
   it never changes the historical data or confirmed PO dates.
3. Click **Inspect** or use **Selected scenario**. Inspect the executive summary,
   weekly attribution, policy evidence, lead-time risks and demand disclosures.
4. Compare each variant with its same-scenario baseline and reference scenario.
   A 95%/99% policy input is not an observed fill rate or a stockout probability.

For the recorded May 18 case with 99% service, +10% unconsumed forecast and a
seven-day eligible PO delay, integrated purchases are **649.501 Kg, 2,102.273 Meter
and 9,700 Nos**. This is a conditional historical scenario, not a production schedule.
The response can be large; calculation latency and page responsiveness still need
current manual verification.

## Procurement Intelligence

Expand **Procurement Intelligence · supplier evaluation and MRP sourcing** in
**Manufacturing MRP**, then click **Evaluate procurement intelligence**.
It uses the top-level planning inputs and independently recalculates that context.
**It does not inherit the selected Scenario Analysis result.** To compare contexts,
check the displayed date, parameters and calculation identifiers.

- Choose **Procurement material** and optionally **Supplier evidence filter · does
  not change allocation eligibility**. Inspect historical prices, scorecards,
  delivery distributions, PO evidence and material dependencies.
- Expand **Historical price transactions** and use **Search price evidence**.
  Final completed-PO on-time delivery is distinct from first-receipt timing.
- Select a recommendation in **Procurement allocation** and click **Compare
  allocation strategies**. Check allocated and unallocated quantities, required
  dates, indicative arrivals and missing-constraint warnings.

At the May 18 cutoff the manufacturing cohort has five suppliers and one observed
supplier per raw material. There is no defensible price competition ranking for
those materials. Missing price-comparison evidence leaves composite scores
unavailable. Quality, current approval, quotes, MOQ and capacity are unverified.
A single observed source is a dependency risk, not proof of unreliability.

The recorded RM-002 June 8 recommendation is **39.650 Kg** at a historical
**USD 5.56/Kg**, producing an indicative extended cost **USD 220.45400**. It remains
**UNVERIFIED**. An unmet required date can leave quantity unallocated. Same-source
strategy equality does not demonstrate savings; these are heuristics, not globally
optimal sourcing or purchase execution.

## Inventory Optimization

Open **Inventory Optimization** and click **Calculate inventory policy** after
reviewing the planning date, cohort, service level, review period and historical
weeks. Blank SKU selection includes the selected cohort. No ERPNext/model service
is required; the page reads the independent SYNTHETIC dataset.

Inspect safety stock, reorder point, target, inventory position, coverage, suggested
quantity and status. Filter **Status**, **ABC class**, **XYZ class** and **Stock UOM**;
**Clear table filters** resets the table selection. ABC/XYZ matrix buttons filter
classes, and clicking a SKU or **Explain** opens its evidence. Historical-demand
and past-forecast-residual uncertainty are alternative assumptions. Missing data
must stay unavailable, not become a fabricated zero.

Align the planning date with MRP before comparing policies; their defaults differ.
Inventory value is a nominal synthetic cost proxy, not live ERPNext FIFO valuation.
The page does not create reorder policies, purchase orders or inventory movements.

## AI Analyst

Open **ERPNext → AI Analyst**. It requires the configured Ollama/compatible model
and cached ERPNext evidence; manufacturing planners do not require that service.

1. Select an example question or ask for actual stock of `LNV-TEST-SKU-PANEL` at
   `Finished Goods - LTC`, then click **Send question**.
2. Inspect the answer, tools used and **Data sources**: company, snapshot ID,
   extraction time and currency. Zero actual stock is distinct from projected stock.
3. Ask for supplier delivery comparisons and open purchase order risks. Check
   eligible sample sizes, tied rankings and source-specific citations.
4. **Clear conversation** clears history; **Check again** rechecks the configured
   service after a connection failure. An unreachable remote endpoint should report
   its error without automatically switching to local Qwen.

Tools read inventory, KPI results/definitions, open POs and risk evidence. They do
not run the MRP, inventory-policy or procurement-intelligence planners. Different
snapshot IDs/times must not be presented as one identical extraction. No business
writes or synchronization are available through these chat tools.
[Agent configuration and limits](AI_AGENT.md)

## Demo simulated operations

| Page and how to open | Try this | Expected result and limits |
| --- | --- | --- |
| **Demo → 总览** | Read the KPI cards. Hover over the demand lines, then compare the warehouse and order-status charts with the inventory and open-order tables. Read 待跟进事项 and 在途到货异常. | Three suppliers, three open POs, 295 available units, two in-transit orders, one ETA exception, three follow-up items. Shanghai has 190 units and Suzhou has 105. PO #1002 is due October 31 and expected November 4. The charts and lists describe a fixed simulation. Follow-up items are informational. |
| **Demo → 供应商** | Find Rhein Motion and Kansai Components. Compare the price, lead time and on-time / received columns. | Three suppliers. Rhein has 0/1 on-time and a 12-day configured lead time, Kansai 1/1 and eight days. Penang has no received sample and one overdue open order. The table has fixed columns and no search, sort or supplier drill-down. |
| **Demo → 采购** | Find PO #1002 and compare its due date, ETA and status. Compare with received PO #1004. | Five POs. #1002 is overdue with 220 PCB-02 at USD 45 each. Two are received and three are open. This table supports inspection only. |
| **Demo → 情景模拟** | Select MTR-01, 供应商交付延期, Rhein Motion and seven days. Click 运行模拟. Then select 运输延期 and PO #1001, or 需求增加 and 7%. | Baseline is 100% fulfilled with five units left. Either seven-day delay yields 55 unmet units, 60.7% fulfillment and USD 1,650 estimated premium. Seven percent more demand yields five unmet units, 96.7% fulfillment and USD 150 estimated premium. Changing inputs clears the previous result. This is a 14-day comparison using pooled demo inventory and mean historical demand. |

## ERPNext operational inventory

Open **ERPNext → Inventory Snapshot**. Read the source, company, snapshot, sync time and status first. Click **刷新库存** to re-read the saved snapshot. The audited source is ERPNext, company Linvanta Test Company, snapshot 3, synchronized November 13, 2026 at 07:49:08 UTC. Refresh returned the same snapshot and 18 positions. The button reads the local API cache. A failed read after a successful load displays the prior results with an error. Retry using the same button.

Scroll the balance table to find `LNV-TEST-SKU-PANEL` at Finished Goods - LTC. Actual quantity is **0.00 Nos**, projected quantity is **16.00 Nos** and stock value is **USD 0.00**. Actual is physical stock. Projected includes ERPNext commitments and plans. Reserved stock, reserved demand, unreserved on-hand, valuation rate and item safety stock have separate columns. The 18 stock values sum to **USD 21,077.10**. 补货策略 shows an empty state because the snapshot has no policies. The page has a scrollable table and no search or edit controls.

## ERPNext intelligence dashboards

Select **ERPNext** in the sidebar, then **Overview**, **Procurement**, **Suppliers**, **Inventory** or **Financial**. Snapshot 1 was extracted November 13, 2026 at 08:00:19 UTC. Click **KPI definitions** for all 35 definitions or a card's **?** for its explanation. Charts have hover details and a **View chart data** disclosure. Two-series charts have buttons to hide and show each series. Some charts plot only the first ten values and list the complete series in the disclosure.

Select Company, Analytics snapshot, Supplier, Item / SKU, Warehouse and optional From/Through dates. Click **Apply filters** and check the chips below the form. Changes apply together and persist across the five subpages. **Clear all filters** restores the default company and latest successful snapshot. Leaving the workspace or reloading resets the filters. Sorting and searching apply to the individual table. Use **Previous** and **Next** to move through eight rows at a time. If the request fails, use **Retry**.

### Overview

1. Clear filters. Read ordered spend, purchase orders, outstanding value, receipts, on-time completion, inventory, overdue POs and financial status.
2. Expect **USD 43,987.02**, **30 POs**, **USD 17,100.94** displayed outstanding, **24 receipts**, **47.1%** final on-time completion, **USD 21,077.10** inventory, **8** overdue POs, and balanced GL.
3. Open the chart data for supplier ranking and warehouse or item value. Compare the line fulfillment and order completion rates. Read the alerts for eight overdue POs, four partial POs, one zero-stock position and five suppliers with observed late completions. Alerts describe the filtered snapshot and have no acknowledgement or assignment controls.

### Procurement

1. Review ordered spend, average PO, outstanding value, price variance and fulfillment. With clear filters, average PO value is **USD 1,466.23**, receipt-to-PO price variance is **USD 0.00** and mean line fulfillment displays **63.3%**.
2. Compare spend by supplier or item, status and outstanding value. Toggle the PO and receipt price series. These prices are shown per stock unit. Compare like items and units.
3. Under **Purchase order lines**, search for `PO-001`, clear search, then click **PO number** to sort ascending and again to reverse. Use pagination on the full table. Quantities are shown in stock UOM. Unit prices use the purchase UOM. Line net amounts exclude header-level adjustments, so compare totals at the proper grain. The receipt price table shows linked PO rate, receipt rate and variance.

### Suppliers

1. Clear filters and inspect five suppliers. Compare first delivery and final completion rates alongside their sample sizes. Fewer than five eligible completions are labeled a small sample.
2. Select two checkboxes under **Compare suppliers** and compare spend, rates, lead time, price variance and fulfillment. The comparison uses the current filters.
3. Click a supplier name in **Supplier scorecard**. Inspect purchase lines, receipt history and delivery milestones. Choose a SKU in price history when it has two positive receipts. **Filter to this supplier** sets the shared filter. **Close supplier detail** returns to the scorecard.
4. Northforge has USD 3,876.65 ordered, five POs, a first-delivery on-time rate of 80% (five eligible lines) and a final on-time completion rate of 66.7% (three eligible lines). Split receipts and returns can move completion later. Price variance is against linked PO rates. A market competitiveness score is unavailable.

### Inventory

1. Clear filters and review **18 positions**, **USD 21,077.10** and **one** zero-stock position. Change **Stock unit** to compare actual and projected quantities within a single unit.
2. Inspect warehouse and SKU value, concentration and movement value. Compare locations without summing incompatible units. Search for PANEL or apply Item / SKU `LNV-TEST-SKU-PANEL` with Warehouse **Finished Goods - LTC**. Expect one position with actual zero and value USD 0.00. Use **Stores - LTC** instead for an empty table.
3. A supplier filter makes inventory unavailable. A date range filters movements and leaves published Bin balances intact. Turnover and days of inventory show Unavailable because representative consumption history is missing. The movement chart shows value change with voucher and leg counts in its labels.

### Financial

1. Clear filters. Expect **USD 43,987.02** ordered, **USD 26,886.10** received, **USD 21,077.10** inventory and **USD 32,695.10** each in GL debit and credit. The GL difference is zero across 54 entries and 27 vouchers.
2. Review the Stock In Hand and receipt accrual charts. With the default scope they show **USD 21,077.10** and **USD 26,886.10**. Open **Reconciliation entries**, search for a voucher, then click its number to inspect the posting accounts and voucher balance. Click **Show all vouchers** to return.
3. Supplier, SKU and warehouse filters qualify whole vouchers. Account balances become unavailable for those dimensions. The three same-account transfers generate no GL entries and remain visible in Inventory movements. Ordered value, receipt value and inventory valuation measure different things.

## Olist e-commerce analytics

Click **Olist Analytics** in the sidebar. Use **Purchase date from/to**, **Customer state**, **Seller state**, **Order status** and **Seller**, then **Apply filters**. **Reset** clears the filters. Selections carry between the five Olist views and reset when leaving this workspace. Hover on chart marks for values. Use **Retry** after a request error.

| Subpage | Demonstration and expected result |
| --- | --- |
| **Overview** | Reset and read 99,441 orders, 96,478 delivered, 96,470 eligible, 89,936 on time and 93.23% on time. Review the score distribution and eight timestamp exclusions. |
| **Delivery Performance** | Apply both states SP, status delivered, and January 1–31, 2018. Expect 2,292 orders and 97.03% on time. Inspect the monthly charts. Change customer state to AC and the end date to January 1 to see an empty result. |
| **Freight Analytics** | Reset. Expect BRL 2,251,909.54 recorded freight and a 16.57% freight/product ratio. Monthly charts summarize matching item rows. |
| **Seller Performance** | Reset. Click **Next** for rows 26–50 of 3,095 and **Previous** to return. Copy the first listed seller ID, enter its first eight characters in **Find seller by ID**, select the exact seller, and apply. Expect one seller. Invalid prefixes such as `xx` show a validation message. Lookup returns up to 25 matches. |
| **Geographic Analysis** | Reset and compare **Customer destinations** and **Seller origins**. Scroll the state tables. Each chart shows the top ten state rows. Multi-seller orders may appear under more than one origin. |

Delivery is measured at order grain using the estimated calendar date. Seller delivery describes associated orders. Olist data is a fixed historical snapshot. The table has no user-controlled sort.

## Legacy Streamlit starter

The separate starter requires the compatibility `requirements.txt` profile and can be opened locally by running `.venv/bin/python -m streamlit run app.py` from the repository. Use **Demo 模拟数据** for the available workflows. The configured account received HTTP 403 on Supplier when **连接 ERPNext** was tested. The modern inventory and analytics pages use their own ERPNext data paths.

| Tab | Demonstration and expected result |
| --- | --- |
| **总览** | Inspect eight demo suppliers, 24 orders, 16 open and eight overdue. The pie, supplier value chart and overdue table use a generated dataset with dates relative to today. |
| **供应商分析** | Compare open and overdue counts across eight suppliers. The rate is overdue open divided by all open orders for the supplier. |
| **采购订单** | Set **订单状态筛选** to **Completed** for eight rows, **To Receive and Bill** for 16, and **全部** for 24. **导出当前筛选结果 CSV** exports the selected table. |
| **AI 分析助手** | In rule mode enter `哪些订单逾期了？` and click **分析**. Expect eight overdue demo orders and a rule-mode label. The optional external model was outside audit coverage. |
| **数据口径与限制** | Read the scope and overdue/value definitions. Currency labels in the legacy live path are fixed to yuan, so this interface is unsuitable for validating USD totals. |

The [earlier functionality audit](PRODUCT_FUNCTIONALITY_AUDIT.md) is historical milestone evidence and predates the current manufacturing planners. Use this guide for current navigation. Legacy Streamlit is retained for historical context and is not the recommended v1.0 demonstration.
