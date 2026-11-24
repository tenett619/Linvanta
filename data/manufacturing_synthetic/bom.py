"""Shared single-level BOM coefficients for evaluation and deterministic planning."""

from decimal import Decimal


def component_factors(boms, lines):
    outputs = {}
    finished = set()
    for row in boms:
        qty = Decimal(str(row["output_qty"]))
        if not qty.is_finite() or qty <= 0 or row["id"] in outputs or row["sku"] in finished:
            raise ValueError("Invalid BOM output quantity or duplicate BOM")
        outputs[row["id"]] = (row["sku"], qty)
        finished.add(row["sku"])
    result = []
    seen = set()
    for row in lines:
        output, batch = outputs[row["bom_id"]]
        qty = Decimal(str(row["qty"]))
        if not qty.is_finite() or qty <= 0:
            raise ValueError("Invalid BOM component quantity")
        key = (output, row["sku"])
        if key in seen or row["sku"] in {value[0] for value in outputs.values()}:
            raise ValueError("Duplicate or multi-level BOM component is unsupported")
        seen.add(key)
        result.append({"finished": output, "component": row["sku"],
                       "factor": qty / batch, "uom": row["stock_uom"], "bom_id": row["bom_id"]})
    return result
