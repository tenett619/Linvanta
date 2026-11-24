# Data dictionary · LNV-SYN-MFG-v1

All CSV rows carry `classification=SYNTHETIC` and a stable `id`. IDs are
unique per table; some derived tables intentionally repeat a source ID.
Every ID starts with `LNV-SYN-MFG-v1-`. Empty strings denote unavailable or
not applicable values. Calendar dates are ISO dates in the simulated local
business calendar. Quantities are decimal stock units. `Nos` is integral;
`Kg` and `Meter` have up to three decimal places. Currency is USD. The files
carry planned business dates and offline states. They contain no ERPNext
voucher names or submitted document evidence.

| CSV | Grain, fields and relationships |
| --- | --- |
| `suppliers` | One dedicated supplier. `name` is the proposed display name and `quoted_lead_days` is its pre-order planning reference. |
| `warehouses` | One dedicated warehouse. `name` is the proposed name and `role` selects raw materials or finished goods. |
| `customers` | One synthetic wholesale account, with `name`. |
| `items` | One SKU, described by `name`, `item_type`, `stock_uom`, dedicated `warehouse_id` and a raw material `supplier_id`. `valuation_rate_usd` is an opening-cost assumption; finished `family` is a zero-based generator grouping. |
| `boms` | One recipe per finished `sku`, per `output_qty` in `stock_uom`. |
| `bom_lines` | Component `sku`, `qty` and `stock_uom` for one output batch, keyed to `bom_id`. |
| `opening_stock` | Starting `qty` per SKU, grouped by `opening_id` for the warehouse opening voucher. Includes `posting_date`, `sku`, `warehouse_id`, `stock_uom` and opening `valuation_rate_usd`. |
| `sales_orders` | One weekly order with `customer_id`, `order_date` and `requested_date`. |
| `sales_lines` | One booked finished SKU on `order_id`. `sku`, `qty`, `stock_uom`, `warehouse_id`, `rate_usd` express demand before any fulfillment. |
| `purchase_orders` | One supplier order with `supplier_id`, `order_date`, `promised_date`, `currency` and oracle `simulated_disruption_days`. |
| `purchase_lines` | Stock order line on `order_id`. `sku`, `qty`, `stock_uom`, `warehouse_id`, `promised_date`, `rate_usd`. |
| `purchase_receipts` | Arrival voucher for `purchase_order_id` on `posting_date`. `sequence` orders split arrivals within the same PO. |
| `receipt_lines` | `receipt_id` and exact `purchase_line_id` plus `sku`, `qty`, `stock_uom`, `warehouse_id`. Proposed rates come from the linked PO line. |
| `work_orders` | One planned finished `sku` build from `bom_id`. `planning_sales_line_id` records the corresponding booking used in the planning run; output is produced into shared FG stock. `start_date`, `planned_finish`, `planned_qty`, `planned_stock_uom`, source and target warehouses are planning fields. `prior_mean_demand`, `backlog_at_plan`, `on_hand_at_plan`, and `open_work_qty_at_plan` are decision inputs. `status`, `completion_date` and `completed_qty` are offline outcomes. `simulated_disruption_days` is an oracle field. |
| `work_order_materials` | Planned raw `sku` requirement in its `stock_uom`. `work_order_id` and `bom_line_id` identify the multiplication inputs for `qty`. |
| `manufacturing_entries` | One simulated Manufacture voucher, `work_order_id`, `posting_date`, `purpose`, `output_qty`. Produced only for completed jobs. |
| `manufacturing_lines` | One consumption or output leg on `entry_id`. `role`, `sku`, `warehouse_id`, `qty`, `stock_uom`; `bom_line_id` is present on consumption. |
| `delivery_notes` | One non-empty weekly shipment to `customer_id` on `posting_date`. |
| `delivery_lines` | Shipment `delivery_id`, exact `sales_line_id` and its `sales_order_id`, `sku`, `warehouse_id`, `qty`, `stock_uom`. Oldest demand is filled first. |
| `inventory_movements` | Chronological generated quantity ledger. `posting_date`, `event_type`, `source_id`, `source_line_id`, `sku`, `warehouse_id`, signed `qty_delta`, resulting `stock_after` and `stock_uom`. Same-date row order is part of reconciliation. |
| `stock_allocations` | Quantity link from incoming `source_movement_id` to `outgoing_movement_id`, with `qty` and `stock_uom`. Replaying these links traces shipments to opening FG or completed jobs, and material issues to opening lots or purchase receipts. |
| `supplier_lead_times` | One PO line, whose ID is the row ID. Records `purchase_order_id`, `supplier_id`, `sku`, `order_date`, `promised_date`, first/final receipts and corresponding lead days. `ordered_qty`, `received_qty`, `outstanding_qty`, `stock_uom`, and `right_censored` are as of the cutoff. |
| `sales_reconciliation` | One Sales Order line, whose ID is the row ID. `sku`, `stock_uom`, `ordered_qty`, `fulfilled_qty`, `outstanding_qty` at the cutoff. |
| `weekly_demand` | Target A, one `week_start` × finished `sku` with `ordered_qty`, `stock_uom`, and original `sales_line_id`. |
| `weekly_fulfillment` | Target B, one week × finished SKU with `delivered_qty` on shipment date. `same_week_fulfilled_qty` and `same_week_unmet_qty` are restricted to the current week's `sales_line_id`. `produced_qty` is manufacture output, a separate measure. |
| `weekly_consumption` | Target C, one week × raw SKU. `consumed_qty` totals Manufacture withdrawals by posting week in `stock_uom`. Zero is observed no simulated manufacture consumption in a complete generated period. |
| `ending_inventory` | Final `as_of` quantity by SKU, `warehouse_id` and `stock_uom`. |

For analytic joins use the per-line keys, not header identifiers alone.
Weeks in the target panels are complete even when there is no shipment or
manufacturing leg. An older sales line shipped this week contributes to
current shipments, while its original demand remains in its booking week.
