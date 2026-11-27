# Standalone demo and presentation script

## Before presenting

Follow the [fresh-clone startup instructions](../README.md#run-the-standalone-demo).
FastAPI serves the built frontend on [localhost:8502](http://127.0.0.1:8502/).
The app opens on the English Demo dashboard by default. A saved language
selection persists for the same browser origin. On a new database, check
for the **SYNTHETIC** disclosure and the demand chart. Demo v3 includes
112 days of demand for seven industrial SKUs, or 784 SKU-day observations.
Weekly Sunday–Saturday totals are the default. **Aggregation** switches
between weekly totals and daily observations. **Last 30 days** filters before
aggregation, so a boundary week may include fewer than seven days. The SKU
checkboxes change only the series shown.

The synthetic series simulates separate production cells. Motors and
couplings run mostly on weekdays, boards have a Saturday shift, and
connectors and bearings have weekend coverage. Fixed seeds make the
SKU-specific weekly workload, daily variation, batch demand and operating
changes reproducible. The Demo scenario still reads daily observations.
See the [safe v2 refresh](../README.md#synthetic-demand-history) for existing stores.

Manufacturing analysis uses a separate synthetic dataset. **Scenario Analysis**
under Demo operates on daily Demo fixture data, while **Scenario Analysis**
inside Manufacturing MRP compares manufacturing planning policies. ERPNext, Olist
and AI Analyst are optional and need separate data or services.

## English demo script, about four minutes

**0:00–0:45 · Dashboard and language switching**\
“Linvanta is a supply chain planning portfolio. This overview uses reproducible
synthetic operations data. The demand chart starts with weekly totals. I can
switch to daily observations and filter by date window or SKU. The Demo workspace switches in place among English,
Simplified Chinese and Russian without changing SKU or supplier identifiers.”

**0:45–1:35 · Plan production and material requirements**\
“Here I use a four-week plan starting May 18, 2026. I choose the pooled
XGBoost forecast, leave all products in scope and explicitly assume overdue
open work orders finish in the first week. The preview shows 591 finished units.
The BOM and weekly netting produce material purchases of 27.373 Kg,
332.069 Meter and 1,758 Nos. Each unit of measure stays separate.”

**1:35–2:20 · Inspect inventory policy and compare the integrated plan**\
“Inventory Optimization explains reorder points, buffers and SKU classifications.
At the same cutoff, I use the 95% service assumption in MRP and turn on Inventory
Policy Integration. The projected purchases become 216.479 Kg, 1,391.582 Meter
and 5,568 Nos. The planner can see the purchase implications of the service
assumption.”

**2:20–3:25 · Compare scenarios and source evidence**\
“The scenario preview shows how revised demand, service assumptions and
confirmed-order delays change the plan. Procurement Intelligence then lets
me inspect historical prices, supplier delivery samples and sourcing coverage
for a material. An indicative allocation still needs planner review. Missing
capacity, current approval or commercial terms are displayed as unavailable.”

**3:25–4:00 · Explain the evidence**\
“The pooled forecast recorded 8.07% four-week WAPE on the synthetic
manufacturing holdout. In a separate Online Retail II research module,
the moving-average baseline led the retail benchmark at 45.41% WAPE.
These results use different datasets and targets. The repository includes
the data lineage, assumptions and reproducibility limits for both.”

## Screenshots

| View | Capture |
| --- | --- |
| English Demo Dashboard | [Default weekly view and seven available SKUs](images/dashboard.png) |
| Russian Demo Dashboard | [Weekly view and localized chart labels](images/dashboard-ru.png) |
| Manufacturing MRP | [Production and purchase requirements](images/manufacturing-mrp.png) |
| Inventory Optimization | [Policy and inventory-health results](images/inventory-optimization.png) |
| Scenario Analysis | [Manufacturing scenario comparison](images/scenario-analysis.png) |
| Procurement Intelligence | [Material-specific supplier evidence](images/procurement-intelligence.png) |

The captures show the release candidate running with the synthetic data.
See the [workflow diagram](PORTFOLIO_WORKFLOW.md) for the handoff between views.

## Automotive sourcing walkthrough

Open **Manufacturing MRP → Procurement Intelligence → RFQ Management &
Quotation Comparison**. Use **Load synthetic automotive RFQ** to reproduce the
[example and its assumptions](RFQ_PROCUREMENT.md), or enter the case using **New
RFQ** and **Add quotation**. Highlight A's 50-unit overbuy, B's lower initial
purchasing commitment, and C's excluded drawing revision. Record B as the
preferred supplier and explain why. Mark the record Awarded and Closed.
Refresh the page, enable **Include closed and archived RFQs**, reopen it,
and download **Export to Excel**.

| Step | Evidence |
| --- | --- |
| Enter the requirement | [RFQ creation form](images/rfq/01-rfq-creation.png) |
| Enter all three offers | [Supplier quotations](images/rfq/02-three-quotations.png) |
| Compare the compatible offers | [Quotation comparison](images/rfq/03-quotation-comparison.png) |
| Save the decision | [Buyer selection and rationale](images/rfq/04-buyer-selection.png) |
| Reopen the closed record | [Persisted RFQ after backend restart](images/rfq/05-saved-rfq-reopened.png) |
| Open the downloaded workbook | [Excel RFQ Summary](images/rfq/06-excel-rfq-summary.png) |
