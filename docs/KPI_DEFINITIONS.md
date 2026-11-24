# Supply Chain KPI Engine

The engine reads one published ERPNext DuckDB snapshot in a read-only
transaction. The metrics endpoint is `GET /api/erpnext/kpis`. The
`GET /api/erpnext/kpis/definitions` endpoint publishes all 35 metric contracts,
including source tables, formulas, grain, time basis, filters, null behavior,
currency and limitations. The [definition module](../sc_platform/erpnext_kpis/definitions.py)
is the source of truth. [The analytics data dictionary](ERPNEXT_ANALYTICS.md)
documents the underlying fields.

## API and shared conventions

```sh
curl -G 'http://127.0.0.1:8502/api/erpnext/kpis' \
  --data-urlencode 'company=Linvanta Test Company' \
  --data-urlencode 'snapshot_id=1' \
  --data-urlencode 'date_to=2026-11-13'
```

Use exact `company`, `supplier`, `item` (SKU) and `warehouse` document names.
Dates are inclusive ISO calendar dates. The API selects the most recent
published snapshot matching the optional company unless `snapshot_id` pins a
specific snapshot. Snapshot metadata includes company, source site, currency,
extraction timestamp, snapshot age, content hash and whether a newer snapshot
exists for that source and company. Age measures time since extraction.
Unavailable data returns HTTP 503, and an unknown snapshot selection returns
404. An inverted date range returns 422.

Money, quantities and ratios are decimal strings in JSON. Rates are fractions
from 0 to 1 where applicable. No currency conversion or cross-company aggregation
is performed. Monetary KPIs use ERPNext's company-currency values. The
manufacturing lab is USD. Olist historical e-commerce data is separate and uses BRL.

Submitted POs and receipts and active stock and GL rows are included.
Missing required amounts yield null for their aggregate. Empty sums yield zero.
Rates with zero eligible observations yield null. The application reports
excluded or unknown observations where they affect a denominator.

## Procurement and supplier performance

PO date filters select the `transaction_date` cohort. Fulfillment and delivery
look at all linked submitted receipts through `fulfillment_as_of`, the earlier
of the requested end date and the snapshot extraction UTC date. A receipt can
affect fulfillment even if it precedes the receipt reporting window.
The cutoff uses a UTC calendar date because the analytics metadata lacks the
ERP site timezone. Standalone receipt and price variance totals use receipt
`posting_date`. Supplier filters qualify headers. Item and warehouse filters
select matching lines. Each matching order or receipt counts once. Under a
warehouse filter, PO fulfillment follows the ordering warehouse and all receipts
linked to the selected line, while standalone receipt totals use the actual
receipt-line warehouse.

| KPI | Formula and source grain |
| --- | --- |
| Total purchase spend | Sum submitted PO `base_grand_total` at header grain. Item/warehouse scopes sum matching line `base_net_amount` and exclude header-level adjustments. Measures ordered commitments. |
| PO count and average PO value | Count distinct qualifying orders. Divide ordered value by order count. |
| Outstanding PO value | For each open line, multiply its base net amount by its unreceived share. Sum the line amounts. This excludes header tax and adjustments. |
| Purchase price variance | At linked receipt-line grain, subtract PO base rate per stock unit from receipt base rate per stock unit and multiply by signed receipt stock quantity. Conversion factor converts rates to stock units. Excludes unlinked or invalid observations. This is a receipt-to-order price measure. |
| PO fulfillment rate | Mean of each eligible PO line's net accepted stock quantity divided by ordered stock quantity, clipped to 0–1. Lines have equal weight and incompatible UOMs are never added. |
| Receipt count and value | Count qualifying submitted receipt headers and sum signed header base totals, or matching line base net amounts under item/warehouse filters. |
| Supplier purchase spend | Group the ordered value calculation by supplier. |
| Supplier on-time delivery rate | Completed lines whose completion date is on or before their due date, divided by completed lines with known due dates. Open lines are outside this denominator. |
| Average supplier lead time | Mean calendar days from PO date to completion for eligible completed lines. First-delivery lead time is reported separately. |
| Supplier delivery performance | Shows first and completed on-time counts and rates, lead-time sample counts, split completion counts and first/completion dates for each PO. |
| Supplier reliability score | On-time completed lines divided by matured eligible lines, including open lines due by as-of. Terminal incomplete lines are excluded. This measures delivery reliability only. |

The due date is the PO item's schedule date, falling back to the PO header.
First delivery is the first positive receipt date. Completion is the first day
of the final interval in which cumulative signed accepted stock quantity stays
at or above ordered quantity through as-of. Returns can reopen a line and reset
completion on redelivery. Quantity changes on the same day are netted. A PO
completes when its last selected line completes.

For example, if 4 of 10 units arrive on October 8, the remaining 6 on October 12,
and the due date is October 10, first delivery is on time and completion is
late. At the October 10 cutoff the line is 40% fulfilled. Its outstanding value
is 60% of its PO line net value.

## Fulfillment

| KPI | Formula |
| --- | --- |
| Outstanding POs | Count nonterminal orders with at least one line that has remaining quantity. |
| Overdue POs | Count outstanding orders with at least one open line whose due date is strictly before as-of. |
| Partially received orders | Count orders with positive received quantity and at least one line with remaining quantity. |
| Fully received orders | Count orders with every selected line received in full. |
| Receipt completion rate | Fully received orders divided by orders with enough data to classify. |

The engine uses the ERP status recorded in the selected snapshot. A historical
cutoff reconstructs receipt quantities and delivery dates, while status remains
the captured status. Closed, completed, cancelled and stopped orders are
terminal for outstanding metrics. Missing dates do not establish overdue status.

## Inventory and warehouse

Inventory valuation sums current Bin `stock_value`. Actual and projected stock
are separate sums grouped by stock UOM. Value is grouped by item and warehouse.
Warehouse distribution reports value, Bin count, value share and quantities
by UOM. Concentration is the largest warehouse's share when total value is
positive and all warehouse values are nonnegative. A zero-stock position is
an existing Bin with `actual_qty = 0`. Missing Bins are outside the count.

Date filters leave the selected snapshot's Bin values intact. Supplier
attribution is unavailable at Bin and stock movement grain. Item and warehouse
scopes match those fields directly.

Movement metrics use active ledger rows within the posting-date range, grouped
by voucher type and Stock Entry type. The metrics report distinct voucher
count, leg count, inbound/outbound quantities by UOM and signed stock-value
change. Transfers have two legs company-wide. Warehouse filtering may include
only one leg.

Inventory turnover requires representative COGS or consumption and average
inventory history. Days of inventory requires representative daily consumption.
The lab's three material issues do not establish those histories. Both metrics
return `unavailable` with a reason.

## Financial

| KPI | Formula |
| --- | --- |
| Inventory valuation | Sum ending Bin stock values in company currency. |
| Stock In Hand | Cumulative debit minus credit on the configured default inventory account through `date_to`, or through the published snapshot. |
| Stock Received But Not Billed | Cumulative credit minus debit on the configured accrual account with the same cutoff. |
| GL debit/credit reconciliation | Sum active debit and credit for the GL posting-date range and report their difference and the number of voucher exceptions. |
| Voucher-level balance | Group active GL rows by voucher type and document name, then compare debit and credit for each voucher. |

Supplier, item and warehouse filters qualify whole vouchers for period GL
metrics. They do not allocate GL lines to products or locations. Cumulative
account balances are unavailable with these dimension filters and ignore
`date_from`. The engine compares current Bin valuation with the default stock
account only for the company-wide current scope. A company using separate
warehouse accounts may need a broader account reconciliation. Same-account
transfers appear in the stock movements and have no GL rows in this dataset.

## Snapshot 1 verification

The lab snapshot contains 30 submitted POs worth **USD 43,987.02**, 24 receipts
worth **USD 26,886.10**, 33 stock-ledger rows, and 18 inventory positions worth
**USD 21,077.10**. Stock In Hand equals the Bin valuation and the accrual balance
is **USD 26,886.10**. The 54 active GL entries total **USD 32,695.10** on each
side across 27 balanced vouchers. The unfiltered fulfillment cohort has 17
fully received POs, 4 partial POs, 13 outstanding POs and 8 overdue POs.
The completed and outstanding counts are disjoint; partial orders are included
in outstanding orders in this dataset.
