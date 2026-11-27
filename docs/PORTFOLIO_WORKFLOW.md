# Business workflow

```mermaid
flowchart TD
    H["Synthetic sales history"] --> F["Frozen finished-goods forecast"]
    F --> C["Forecast consumption and weekly master production schedule"]
    C --> B["BOM explosion and stock-UOM conversion"]
    B --> N["Net by warehouse using inventory and scheduled receipts"]
    I["Safety stock, service level and reorder policy"] --> N
    N --> R["Time-phased production and purchase suggestions"]
    R --> X["Compare baseline and disruption scenarios"]
    R --> S["Compare supplier price, lead time and eligibility evidence"]
    X --> P["Planner reviews assumptions and trade-offs"]
    S --> P
```

1. **Plan finished goods.** Choose a cutoff, planning horizon and frozen
   forecast. Combine the forecast with booked demand using forecast consumption.
2. **Translate demand to materials.** Inspect weekly planned production, BOM
   coefficients, unit conversions and net requirements against on-hand stock
   and eligible scheduled receipts.
3. **Apply inventory policy.** Preview safety stock and reorder settings with a
   chosen service-level assumption. Compare baseline requirements with those
   after buffering. Interpret Kg, Meter and Nos separately.
4. **Stress-test the plan.** Compare baseline with higher demand, changed
   service levels or delayed confirmed inbound supply. Review assumed versus
   confirmed supply and inspect the affected weeks.
5. **Review sourcing.** Inspect per-item purchase price and receipt lead-time
   evidence, sample sizes and eligibility. Indicative alternatives need planner
   review. Scenario choices do not automatically feed the sourcing preview.

The independent retail benchmark stops at forecast evaluation. It does not
supply finished-goods demand to this manufacturing workflow. [Evaluation](PORTFOLIO_EVALUATION.md)

## From a procurement suggestion to a buyer decision

Review MRP purchase suggestions for timing and quantity, then create a local RFQ
for the part you want to source. Compare quotations from suppliers within the
same commercial group. Previous supplier performance can inform buyer judgment
while the RFQ evaluates current quoted terms. Review overbuy and the purchasing
commitment, confirm the drawing, then record the selected quotation and rationale.
Mark the RFQ Awarded and Closed and export the Excel workbook for review.
See the [synthetic automotive example](RFQ_PROCUREMENT.md).
