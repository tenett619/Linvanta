"""Company-currency accounting KPIs at whole-voucher grain."""

from .rules import group, sum_complete
from .stock import unavailable


def financial(data, filters, inventory_value):
    allowed = set()
    if filters.supplier or filters.line_filtered:
        # Build eligibility from the whole snapshot; the GL window uses GL posting dates.
        purchase_tables = (("Purchase Order", "fact_purchase_orders", "fact_purchase_order_items"),
                           ("Purchase Receipt", "fact_purchase_receipts", "fact_purchase_receipt_items"))
        for doctype, headers, details in purchase_tables:
            matching = {line["parent"] for line in data[details] if filters.line(line)}
            allowed.update((doctype, row["name"]) for row in data[headers]
                           if filters.vendor(row) and (not filters.line_filtered or row["name"] in matching))
        if not filters.supplier:
            stock_entries = {row["voucher_no"] for row in data["fact_stock_ledger_entries"]
                             if row["voucher_type"] == "Stock Entry" and filters.line(row)}
            allowed.update(("Stock Entry", name) for name in stock_entries)
    restrict = bool(filters.supplier or filters.line_filtered)
    entries = [row for row in data["fact_gl_entries"] if filters.includes(row["posting_date"])
               and (not restrict or (row["voucher_type"], row["voucher_no"]) in allowed)]
    vouchers = []
    for (kind, name), rows in sorted(group(entries, lambda row: (row["voucher_type"], row["voucher_no"])).items()):
        debit, credit = (sum_complete(row[side] for row in rows) for side in ("debit", "credit"))
        difference = None if debit is None or credit is None else debit - credit
        vouchers.append({"voucher_type": kind, "voucher_no": name, "ledger_rows": len(rows),
                         "debit": debit, "credit": credit, "difference": difference,
                         "balanced": None if difference is None else difference == 0})
    debit, credit = (sum_complete(row[side] for row in entries) for side in ("debit", "credit"))
    company = data["dim_company"][0]

    def account_balance(field, *, debit_normal):
        if restrict:
            return unavailable("Account balances have no supplier, item or warehouse allocation")
        account = company[field]
        if not account:
            return unavailable("Company default account is missing")
        rows = [row for row in data["fact_gl_entries"] if row["account"] == account
                and (filters.date_to is None or (row["posting_date"] is not None and row["posting_date"] <= filters.date_to))]
        debits, credits = (sum_complete(row[side] for row in rows) for side in ("debit", "credit"))
        if debits is None or credits is None:
            return unavailable("Account has missing debit or credit values")
        return {"status": "available", "account": account, "value": (debits - credits) if debit_normal else (credits - debits)}

    stock_in_hand = account_balance("default_inventory_account", debit_normal=True)
    accrual = account_balance("stock_received_but_not_billed", debit_normal=False)
    comparable = filters.date_to is None and stock_in_hand["status"] == "available" and inventory_value is not None
    return {
        "inventory_valuation": inventory_value, "stock_in_hand": stock_in_hand,
        "stock_received_but_not_billed": accrual,
        "inventory_to_stock_in_hand_difference": inventory_value - stock_in_hand["value"] if comparable else None,
        "gl_debit_credit_reconciliation": {
            "dimension_scope": "whole_vouchers", "ledger_rows": len(entries), "debit": debit, "credit": credit,
            "difference": None if debit is None or credit is None else debit - credit,
            "voucher_count": len(vouchers), "unbalanced_vouchers": sum(v["balanced"] is False for v in vouchers),
            "unknown_balance_vouchers": sum(v["balanced"] is None for v in vouchers),
        },
        "voucher_level_accounting_balance": vouchers,
    }
