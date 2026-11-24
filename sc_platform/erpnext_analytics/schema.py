"""Analytical grains and source field types for ERPNext v16."""

TEXT = "VARCHAR"
NUMBER = "DECIMAL(24,9)"
INTEGER = "INTEGER"
DATE = "DATE"
TIME = "TIME"
STAMP = "TIMESTAMP"


def fields(text="", number="", integer="", date="", time="", timestamp=""):
    return {
        column: kind
        for names, kind in zip((text, number, integer, date, time, timestamp),
                               (TEXT, NUMBER, INTEGER, DATE, TIME, STAMP), strict=True)
        for column in names.split()
    }


MASTER = {
    "Company": ("dim_company", fields("company_name abbr default_currency valuation_method default_inventory_account "
                                     "stock_received_but_not_billed stock_adjustment_account")),
    "Supplier": ("dim_supplier", fields("supplier_name supplier_group supplier_type default_currency", integer="disabled")),
    "Item": ("dim_item", fields("item_code item_name item_group stock_uom valuation_method",
                               "safety_stock", "is_stock_item disabled lead_time_days")),
    "Item Group": ("dim_item_group", fields("item_group_name parent_item_group", integer="is_group")),
    "Supplier Group": ("dim_supplier_group", fields("supplier_group_name parent_supplier_group", integer="is_group")),
    "Warehouse": ("dim_warehouse", fields("company warehouse_name parent_warehouse warehouse_type account",
                                         integer="is_group disabled is_rejected_warehouse")),
    "UOM": ("dim_uom", fields("uom_name", integer="enabled must_be_whole_number")),
    "Account": ("dim_account", fields("company account_name account_currency parent_account account_number "
                                     "account_type root_type report_type", integer="is_group disabled")),
}
PURCHASE = fields("company supplier currency status taxes_and_charges",
                  "conversion_rate total_qty net_total grand_total base_net_total base_grand_total "
                  "total_taxes_and_charges base_total_taxes_and_charges per_billed")
FACT = {
    "Purchase Order": ("fact_purchase_orders", PURCHASE | fields(number="per_received", date="transaction_date schedule_date",
                                                                 time="transaction_time")),
    "Purchase Receipt": ("fact_purchase_receipts", PURCHASE | fields("return_against", "per_returned", "is_return",
                                                                     "posting_date", "posting_time")),
    "Stock Entry": ("fact_stock_entries", fields("company stock_entry_type purpose",
                                                  "total_incoming_value total_outgoing_value total_additional_costs "
                                                  "value_difference", "is_return", "posting_date", "posting_time")),
    "Stock Ledger Entry": ("fact_stock_ledger_entries", fields(
        "company item_code warehouse stock_uom voucher_type voucher_no voucher_detail_no fiscal_year stock_queue",
        "actual_qty qty_after_transaction incoming_rate outgoing_rate valuation_rate stock_value stock_value_difference",
        "is_cancelled", "posting_date", "posting_time", "posting_datetime")),
    "Bin": ("fact_inventory_snapshots", fields(
        "company item_code warehouse stock_uom",
        "actual_qty reserved_stock reserved_qty reserved_qty_for_production reserved_qty_for_sub_contract "
        "reserved_qty_for_production_plan projected_qty valuation_rate stock_value ordered_qty indented_qty planned_qty")),
    "GL Entry": ("fact_gl_entries", fields(
        "company account account_currency transaction_currency voucher_type voucher_no voucher_subtype against "
        "against_voucher_type against_voucher cost_center party_type party fiscal_year",
        "debit credit debit_in_account_currency credit_in_account_currency debit_in_transaction_currency "
        "credit_in_transaction_currency transaction_exchange_rate",
        "is_cancelled", "posting_date")),
}
ITEM = fields("item_code uom stock_uom warehouse expense_account cost_center",
              "qty conversion_factor stock_qty rate base_rate net_amount base_net_amount amount")
CHILD = {
    "Purchase Order": ("Purchase Order Item", "fact_purchase_order_items",
                       ITEM | fields(number="received_qty returned_qty", date="schedule_date")),
    "Purchase Receipt": ("Purchase Receipt Item", "fact_purchase_receipt_items",
                         ITEM | fields("purchase_order purchase_order_item purchase_receipt_item",
                                       "received_qty received_stock_qty rejected_qty returned_qty valuation_rate "
                                       "item_tax_amount landed_cost_voucher_amount")),
    "Stock Entry": ("Stock Entry Detail", "fact_stock_entry_items", fields(
        "item_code uom stock_uom s_warehouse t_warehouse expense_account cost_center",
        "qty conversion_factor transfer_qty basic_rate basic_amount valuation_rate amount additional_cost")),
}
COMMON = fields("name", integer="docstatus", timestamp="creation modified")
PARENT = fields("parent parenttype parentfield", integer="idx")
TABLES = {table: COMMON | columns for table, columns in (MASTER | FACT).values()}
TABLES.update({table: COMMON | PARENT | columns for _, table, columns in CHILD.values()})
