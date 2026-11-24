"""Assemble consistent category results from one analytical snapshot."""

from dataclasses import asdict
from datetime import datetime, timezone
from decimal import localcontext

from .dashboard import details
from .financial import financial
from .procurement import fulfillment, procurement, purchase_scope, supplier_performance
from .stock import inventory_and_warehouse


def calculate(data, snapshot, filters, *, dashboard=False):
    extracted_day = snapshot["extracted_at"].date()
    as_of = min(filters.date_to or extracted_day, extracted_day)
    with localcontext() as context:
        context.prec = 38
        orders, receipts, receipt_lines, po_lines = purchase_scope(data, filters, as_of)
        fulfillment_metrics, open_value = fulfillment(orders, as_of)
        inventory, warehouse = inventory_and_warehouse(data, filters)
        categories = {
            "procurement": procurement(orders, receipts, receipt_lines, po_lines, open_value,
                                       line_filtered=filters.line_filtered),
            "supplier": supplier_performance(orders, data["dim_supplier"], as_of),
            "inventory": inventory,
            "warehouse": warehouse,
            "fulfillment": fulfillment_metrics,
            "financial": financial(data, filters, inventory["total_inventory_value"]),
        }
        detail = details(data, filters, as_of, orders, receipts, receipt_lines, po_lines, categories["financial"]) if dashboard else None
    result = {
        "snapshot": snapshot | {"age_seconds": max(0, int((datetime.now(timezone.utc) - snapshot["extracted_at"]).total_seconds()))},
        "filters": asdict(filters), "fulfillment_as_of": as_of, "categories": categories,
    }
    if dashboard:
        result["dashboard"] = detail
    return result
