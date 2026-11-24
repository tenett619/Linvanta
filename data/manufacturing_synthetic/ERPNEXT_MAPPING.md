# ERPNext v16.54.0 mapping · offline design

Target site is the existing Linvanta Test Company. This release provides
synthetic staging tables and a reconciliation ledger. It contains no
importer or live ERPNext mappings tested against the site.

| Staging CSVs | Intended ERPNext mapping and preflight |
| --- | --- |
| `suppliers`, `warehouses`, `customers`, `items` | Supplier, Warehouse, Customer, Item. Verify existing groups, territory, parent warehouse, company abbreviation, accounts, stock UOMs and USD defaults. Use the two new dedicated warehouses. The new master IDs stay separate from the earlier pilot. |
| `boms`, `bom_lines` | BOM with output item and batch quantity, BOM Item with normalized stock quantities. Verify item/UOM links, default BOM policy and valid routing settings. |
| `opening_stock` | Two opening-purpose Stock Reconciliation vouchers, one per warehouse. Validate posting time, quantity, valuation and appropriate opening accounting. |
| `sales_orders`, `sales_lines` | Sales Order transaction/delivery dates, synthetic customer, item, warehouse, qty and USD rate. Save the live child row identifiers for deliveries. |
| `purchase_orders`, `purchase_lines` | Purchase Order and rows with synthetic supplier, dates, warehouse, stock quantity and rate. Revalidate zero unintended taxes and no Item Price side effects. Save the row-ID mapping. |
| `purchase_receipts`, `receipt_lines` | Purchase Receipt and receipt rows linked through both `purchase_order` and the actual live PO item row. Supplier and rates come from the mapped PO. Leave 12 planned open POs without receipts. |
| `work_orders`, `work_order_materials` | Work Order production item, approved BOM, planned quantity and dates, source/target warehouses. Let ERPNext calculate required child rows and compare them to the staging quantities. Keep the planning sales linkage in the manifest unless the installed version supports the intended link semantics. |
| `manufacturing_entries`, `manufacturing_lines` | Standard Work Order-linked Stock Entry, purpose Manufacture. Configure or verify the existing approved backflush workflow before import. The pilot must prove exactly one issue per component and one finished receipt. Stop if the site requires an additional WIP workflow or setting change. |
| `delivery_notes`, `delivery_lines` | Delivery Note with customer and posting date. Rows carry the mapped Sales Order and live sales child identities, warehouse, UOM and fulfilled quantities. Verify partial fulfillment and backlog. |
| `inventory_movements`, `stock_allocations`, target panels, reconciliation | Verification inputs only. Compare normal posted ERPNext Stock Ledger/GL/stock balances after submission. Lot links validate quantities offline; actual FIFO valuation and accounting require live pilot reconciliation. |

Use stable staging IDs and visible SYNTHETIC remarks where supported.
Map the actual ERPNext document names and row identifiers after successful
writes. Preserve order of events and ERPNext's assigned document statuses.
The simulated manufacturing outcomes are not ERPNext submissions. No
direct inserts into Stock Ledger Entry, GL Entry or Bin are planned.

Before any import, run the live GET-only collision, accounting, fiscal-year,
posting restrictions, installed fields, and permissions preflight. Make and
verify a fresh complete site backup. Obtain approval for a pilot chain and
subsequent import stages. In the pilot, reconcile a split receipt and a
material-to-finished-to-delivered chain against the expected quantities,
valuation and accounting before proceeding.
