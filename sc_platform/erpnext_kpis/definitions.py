"""Public metric contracts, shared by the API and KPI documentation."""

PO = "fact_purchase_orders + fact_purchase_order_items"
PR = "fact_purchase_receipts + fact_purchase_receipt_items"
DELIVERY = f"{PO}; {PR} linked by purchase_order_item and purchase_order"
BIN = "fact_inventory_snapshots"
SLE = "fact_stock_ledger_entries + fact_stock_entries"
GL = "fact_gl_entries"
PO_DATE = "PO transaction_date cohort; receipts through fulfillment_as_of"
CURRENT = "Published snapshot; date filters do not change Bin measures"
POSTED = "Inclusive posting_date range"
PO_FILTER = "Submitted POs; supplier on header; item/warehouse on PO lines"
PR_FILTER = "Submitted receipts; supplier on header; item/warehouse on receipt lines"
STOCK_FILTER = "Company, item and warehouse; supplier unavailable"
GL_FILTER = "Active GL rows; item/warehouse/supplier qualify whole vouchers"
ACCOUNT_FILTER = "Company only; date_to cutoff; date_from ignored"
BASE = "Company base currency; uses ERPNext base values"
NONE = "Not monetary"
NULL_RATIO = "Null for zero eligible denominator"
NULL_SUM = "Zero for empty set; null if a contributing value is missing"
DELIVERY_LIMIT = "Signed receipt stock quantities; daily netting; no supplier ASN or carrier timestamps"


def metric(category, definition, formula, source_tables, grain, time_dimension, filters,
           null_handling, currency, limitations):
    return dict(category=category, definition=definition, formula=formula, source_tables=source_tables,
                aggregation_grain=grain, time_dimension=time_dimension, filtering_rules=filters,
                null_handling=null_handling, currency_treatment=currency, known_limitations=limitations)


DEFINITIONS = {
    "total_purchase_spend": metric("procurement", "Ordered purchase value", "Sum base_grand_total; with item/warehouse sum matching base_net_amount",
                                   PO, "PO header or selected PO line", PO_DATE, PO_FILTER, NULL_SUM, BASE,
                                   "Ordered commitments; no invoices or payments. Filtered net excludes header-level adjustments."),
    "purchase_order_count": metric("procurement", "Submitted orders in cohort", "Count distinct PO names", PO, "PO", PO_DATE,
                                    PO_FILTER, "Zero for empty cohort", NONE, "A matching child qualifies the order once"),
    "average_purchase_order_value": metric("procurement", "Mean ordered value", "Total purchase spend / purchase order count",
                                          PO, "PO", PO_DATE, PO_FILTER, "Null when spend is unknown or order count is zero", BASE,
                                          "Filtered value is the matching portion of each order"),
    "outstanding_purchase_order_value": metric("procurement", "Open line value at PO prices",
                                               "Sum base_net_amount × max(ordered − net received, 0) / ordered",
                                               DELIVERY, "PO line", PO_DATE, PO_FILTER + "; exclude terminal orders",
                                               "Null if any open contribution is unknown", BASE, "Excludes header tax and adjustments; uses current ERP status"),
    "purchase_price_variance": metric("procurement", "Receipt price variance against linked PO",
                                      "Sum (receipt base_rate / receipt conversion_factor − PO base_rate / PO conversion_factor) × signed receipt stock_qty",
                                      DELIVERY, "Receipt line", POSTED, PR_FILTER,
                                      "Exclude invalid or unlinked lines; null when none eligible", BASE,
                                      "Receipt-to-order variance; no standard cost, invoice price, or market benchmark"),
    "purchase_order_fulfillment_rate": metric("procurement", "Mean line-level fulfillment",
                                             "Mean of net receipt stock quantity / ordered stock quantity, clipped to [0,1]",
                                             DELIVERY, "PO line equally weighted", PO_DATE, PO_FILTER,
                                             "Exclude invalid quantity lines; " + NULL_RATIO, NONE, DELIVERY_LIMIT),
    "purchase_receipt_count": metric("procurement", "Submitted receipts in period", "Count distinct receipt names", PR,
                                     "Receipt header", POSTED, PR_FILTER, "Zero for empty period", NONE, "Includes submitted returns"),
    "purchase_receipt_value": metric("procurement", "Net signed receipt value",
                                     "Sum base_grand_total; with item/warehouse sum matching base_net_amount", PR,
                                     "Receipt header or selected receipt line", POSTED, PR_FILTER, NULL_SUM, BASE,
                                     "Includes signed returns; filtered net excludes header adjustments"),
    "supplier_on_time_delivery_rate": metric("supplier", "On-time completion of delivered lines",
                                             "Completed lines on or before due date / completed lines with due dates",
                                             DELIVERY, "PO line per supplier", PO_DATE, PO_FILTER, NULL_RATIO, NONE,
                                             "Uses line schedule then header schedule; open lines excluded; " + DELIVERY_LIMIT),
    "average_supplier_lead_time": metric("supplier", "Mean days to line completion", "Mean of completion date minus PO transaction date",
                                        DELIVERY, "Completed PO line per supplier", PO_DATE, PO_FILTER,
                                        "Exclude missing or negative intervals; " + NULL_RATIO, NONE, DELIVERY_LIMIT),
    "supplier_purchase_spend": metric("supplier", "Ordered value per supplier", "Total purchase spend grouped by supplier",
                                      PO, "Supplier, from header or selected lines", PO_DATE, PO_FILTER, NULL_SUM, BASE,
                                      "Same ordered value and line-filter rules as total purchase spend"),
    "supplier_delivery_performance": metric("supplier", "First delivery and final completion performance",
                                            "First positive receipt date; completion is start of final interval with net quantity ≥ ordered; order completes at latest line completion",
                                            DELIVERY, "PO line and order, grouped by supplier", PO_DATE, PO_FILTER,
                                            "Missing dates excluded from corresponding denominators; rates null when denominator zero",
                                            NONE, DELIVERY_LIMIT + "; selected lines define completion under item/warehouse filters"),
    "supplier_reliability_score": metric("supplier", "On-time completion across matured commitments",
                                         "On-time matured lines / lines with due date ≤ as-of, including still-open lines",
                                         DELIVERY, "PO line per supplier", PO_DATE, PO_FILTER + "; exclude terminal incomplete lines",
                                         "Exclude missing due/invalid quantity; " + NULL_RATIO, NONE,
                                         "Single auditable delivery score; no quality, pricing, or risk weights"),
    "total_inventory_value": metric("inventory", "Ending stock valuation", "Sum Bin stock_value", BIN, "Bin", CURRENT,
                                    STOCK_FILTER, NULL_SUM, BASE, "Current stock only; date ranges do not reconstruct historical Bins"),
    "actual_stock_quantity": metric("inventory", "Physical on-hand stock", "Sum actual_qty by stock UOM", BIN, "Stock UOM", CURRENT,
                                    STOCK_FILTER, NULL_SUM, NONE, "No cross-UOM total"),
    "projected_stock_quantity": metric("inventory", "ERPNext projected stock", "Sum projected_qty by stock UOM", BIN, "Stock UOM",
                                       CURRENT, STOCK_FILTER, NULL_SUM, NONE, "Includes plans and commitments"),
    "inventory_distribution_by_warehouse": metric("inventory", "Inventory value and quantities by warehouse",
                                                   "Sum stock_value and quantities by warehouse and UOM; value share = warehouse / total",
                                                   BIN, "Warehouse and UOM", CURRENT, STOCK_FILTER, NULL_SUM + "; " + NULL_RATIO,
                                                   BASE, "Based on the selected Bin scope"),
    "stock_value_by_item": metric("inventory", "Ending stock value per SKU", "Sum stock_value per item_code", BIN, "SKU", CURRENT,
                                  STOCK_FILTER, NULL_SUM, BASE, "Based on the selected Bin scope"),
    "inventory_turnover": metric("inventory", "Inventory consumption relative to average inventory",
                                 "Representative period COGS / average inventory value", f"{SLE}; {BIN}", "Company or selected stock scope",
                                 "Representative consumption period", STOCK_FILTER, "Unavailable in current dataset", BASE,
                                 "No representative COGS and average inventory history"),
    "days_of_inventory": metric("inventory", "Stock coverage at observed consumption", "On-hand stock / representative daily consumption",
                                 f"{SLE}; {BIN}", "SKU and stock UOM", "Representative consumption period", STOCK_FILTER,
                                 "Unavailable in current dataset", NONE, "Seed material issues do not establish representative consumption"),
    "inventory_value_by_warehouse": metric("warehouse", "Ending inventory value per warehouse", "Sum stock_value per warehouse", BIN,
                                           "Warehouse", CURRENT, STOCK_FILTER, NULL_SUM, BASE, "Based on selected Bins"),
    "stock_distribution": metric("warehouse", "Physical and projected stock per warehouse", "Sum actual_qty and projected_qty by warehouse and UOM",
                                  BIN, "Warehouse and UOM", CURRENT, STOCK_FILTER, NULL_SUM, NONE, "No cross-UOM totals"),
    "warehouse_concentration": metric("warehouse", "Largest warehouse share of selected inventory value", "Max warehouse stock_value / total stock_value",
                                       BIN, "Selected warehouses", CURRENT, STOCK_FILTER, "Null if total is nonpositive, unknown or a warehouse is negative",
                                       NONE, "Measures value concentration in the selected scope"),
    "zero_stock_positions": metric("warehouse", "Existing positions with zero physical stock", "Count Bins where actual_qty = 0", BIN, "Bin",
                                    CURRENT, STOCK_FILTER, "Null quantities excluded and counted separately", NONE,
                                    "SKU–warehouse pairs without Bins are outside the denominator"),
    "stock_movement_summary": metric("warehouse", "Posted warehouse stock movements", "Count ledger legs and distinct vouchers; sum signed value and report inbound/outbound quantities by UOM",
                                      SLE, "Voucher type / stock entry type / UOM", POSTED, STOCK_FILTER + "; active stock ledger",
                                      NULL_SUM, BASE, "Transfers have two legs; a warehouse filter can select just one"),
    "outstanding_purchase_orders": metric("fulfillment", "Orders with an unreceived selected line", "Count POs with any line remaining",
                                          DELIVERY, "PO", PO_DATE, PO_FILTER + "; exclude terminal orders", "Exclude and report unclassifiable orders",
                                          NONE, "Uses current ERP status"),
    "overdue_purchase_orders": metric("fulfillment", "Outstanding orders with a past-due open line",
                                      "Count outstanding POs with remaining quantity and due date < as-of", DELIVERY, "PO", PO_DATE,
                                      PO_FILTER + "; exclude terminal orders", "Missing due date does not qualify; report unknown-due orders",
                                      NONE, "Due date today is not overdue"),
    "partially_received_orders": metric("fulfillment", "Partly delivered orders", "Count POs with some received quantity and any line remaining",
                                        DELIVERY, "PO", PO_DATE, PO_FILTER, "Exclude and report unclassifiable orders", NONE, DELIVERY_LIMIT),
    "fully_received_orders": metric("fulfillment", "Completely delivered orders", "Count POs with all selected lines received in full",
                                    DELIVERY, "PO", PO_DATE, PO_FILTER, "Exclude and report unclassifiable orders", NONE, DELIVERY_LIMIT),
    "receipt_completion_rate": metric("fulfillment", "Share of classifiable POs fully received", "Fully received orders / classifiable orders",
                                      DELIVERY, "PO", PO_DATE, PO_FILTER, NULL_RATIO, NONE, "Equal PO weighting; includes terminal submitted POs"),
    "inventory_valuation": metric("financial", "Ending stock valuation from Bins", "Sum stock_value", BIN, "Bin", CURRENT, STOCK_FILTER,
                                   NULL_SUM, BASE, "Compared to default stock account only in unfiltered current scope"),
    "stock_in_hand": metric("financial", "Default stock account balance", "Sum debit − credit for configured inventory account", GL + "; dim_company",
                            "Company default inventory account", "Cumulative through date_to or full snapshot", ACCOUNT_FILTER, NULL_SUM, BASE,
                            "Default account only; source coverage and warehouse overrides can affect reconciliation"),
    "stock_received_but_not_billed": metric("financial", "Receipt accrual account balance", "Sum credit − debit for configured accrual account",
                                            GL + "; dim_company", "Company accrual account", "Cumulative through date_to or full snapshot",
                                            ACCOUNT_FILTER, NULL_SUM, BASE, "Analytical GL coverage; no invoice or payable balance model"),
    "gl_debit_credit_reconciliation": metric("financial", "Aggregate GL balance and voucher exceptions", "Sum debit, credit and difference; count unbalanced vouchers",
                                             GL, "GL row and voucher", POSTED, GL_FILTER, NULL_SUM, BASE,
                                             "Item/warehouse/supplier filters select complete vouchers; no allocation of GL amounts"),
    "voucher_level_accounting_balance": metric("financial", "Debit and credit for each accounting voucher", "Group by voucher_type and voucher_no; sum debit and credit",
                                               GL, "Voucher", POSTED, GL_FILTER, NULL_SUM, BASE,
                                               "Vouchers without GL, such as same-account transfers, are absent"),
}
