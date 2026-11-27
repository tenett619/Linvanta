"""Export the persisted RFQ and its current comparison as a review workbook."""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from textwrap import wrap

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

UNVERIFIED = "UNVERIFIED"


def day(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


def amount(value):
    if value is None:
        return UNVERIFIED
    number = Decimal(value)
    # Excel stores only 15 significant digits; preserve longer exact values as text.
    return value if len(number.normalize().as_tuple().digits) > 15 else number


def table(sheet, headers, rows, widths, *, money_columns=(), currency_column=None):
    sheet.append(headers)
    for row in rows:
        sheet.append([ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value for value in row])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.sheet_view.showGridLines = False
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for row in sheet.iter_rows():
        lines = 1
        for cell in row:
            header = cell.row == 1
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if isinstance(cell.value, str):
                # Store untrusted strings, including Excel formula prefixes, as literal text.
                cell.data_type = "s"
                width = max(6, int(widths[cell.column - 1] * .87) - 2)
                lines = max(lines, sum(max(1, len(wrap(line, width))) for line in cell.value.split("\n")))
            elif isinstance(cell.value, datetime):
                cell.number_format = "yyyy-mm-dd hh:mm"
            elif isinstance(cell.value, date):
                cell.number_format = "yyyy-mm-dd"
            elif isinstance(cell.value, Decimal):
                if cell.column in money_columns:
                    currency = row[currency_column - 1].value
                    code = f'"{currency}" ' if len(currency) == 3 else ""
                    cell.number_format = code + "#,##0.00####"
                else:
                    cell.number_format = "#,##0" if cell.value % 1 == 0 else "#,##0.000"
            cell.font = Font(name="Calibri", color="FFFFFF" if header else "17243B", bold=header)
            if header or cell.row % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="1A3053" if header else "EDF3FA")
        sheet.row_dimensions[row[0].row].height = min(409, max(30 if row[0].row == 1 else 22, 16 * lines + 8))


def workbook_bytes(rfq):
    workbook = Workbook()
    summary = workbook.active
    summary.title = "RFQ Summary"
    quotes = workbook.create_sheet("Supplier Quotations")
    results = workbook.create_sheet("Comparison Results")
    notes = workbook.create_sheet("Assumptions & Limitations")
    req = rfq["requirement"]
    uom = "PCS" if req["uom"] == "Nos" else req["uom"]
    date_label = rfq["date_label"]
    date_check = "Readiness Date Check" if date_label == "Estimated Supplier Readiness Date" else "Named Location Date Check"
    decision = rfq["decision"] or {}
    active_selection = decision.get("state") == "current"
    decision_status = "Needs re-evaluation" if decision and not active_selection else "Current" if active_selection else "Not recorded"
    table(summary, ("RFQ field", "Value"), [
        ("RFQ Reference", rfq["buyer_reference"] or "No external reference assigned"),
        ("Internal Record ID", rfq["id"]), ("Buyer part number", req["buyer_part_number"]),
        ("Part description", rfq["display_description"]), ("Drawing Revision", req["drawing_revision"]),
        ("Required quantity", amount(req["quantity"])), ("UOM", uom),
        ("Required delivery date", day(req["required_date"])), ("Comparison date", day(rfq["as_of"])),
        ("Status", rfq["status"]), ("Archived at UTC", rfq["archived_at"] or "—"),
        ("Initial source", rfq["source"]), ("Decision status", decision_status),
        ("Selected supplier", decision["supplier"] if active_selection else "—"),
        ("Awarded supplier", rfq["awarded_supplier"] or "—"),
        ("Buyer decision rationale", decision.get("rationale", "—")),
        ("Prior supplier requiring review", decision["supplier"] if decision and not active_selection else "—"),
        ("Suppliers awaiting quotation", ", ".join(rfq["missing_suppliers"]) or "—"),
    ], (31, 66))
    by_quote = {row["quote_id"]: row for row in rfq["results"]}
    quote_rows = []
    for entry in rfq["history"]:
        quote = entry["quotation"]
        row = by_quote.get(quote["id"]) if entry["active"] else None
        quote_rows.append((
            quote["supplier"], quote["supplier_part_number"] or UNVERIFIED, entry["revision"],
            "Active" if entry["active"] else "Historical", entry["recorded_at"].replace("T", " ").removesuffix("+00:00"), entry["source"],
            amount(quote["unit_price"]), quote["currency"] or UNVERIFIED, amount(quote["moq"]),
            amount(row["quoted_subtotal"]) if row else "—", quote["lead_days"] if quote["lead_days"] is not None else UNVERIFIED,
            quote["payment_terms"] or UNVERIFIED, quote["incoterm"] or UNVERIFIED, quote["delivery_location"] or UNVERIFIED,
            day(quote["valid_through"]) or UNVERIFIED, quote["specification"], quote["drawing_revision"] or UNVERIFIED,
            row["status"] if row else "Historical",
            "; ".join([*row["issues"], *row["risks"]]) if row else "Inactive revision; outside current comparison",
        ))
    table(quotes, ("Supplier", "Supplier part number", "Quote Revision", "Version status", "Recorded UTC", "Source",
                   f"Unit Price / {uom}", "Currency", f"MOQ ({uom})", "Current quote subtotal", "Lead days", "Payment terms",
                   "Incoterm", "Named Delivery Location", "Valid through", "Specification", "Drawing Revision",
                   "Eligibility", "Exclusion reasons and risks"),
          quote_rows, (23, 22, 12, 14, 28, 16, 19, 12, 12, 20, 12, 29, 12, 22, 16, 18, 15, 16, 43),
          money_columns=(7, 10), currency_column=8)
    result_rows = []
    for entry in rfq["quotations"]:
        quote = entry["quotation"]
        row = by_quote[quote["id"]]
        delivery = row["estimated_delivery_date"]
        selected = active_selection and decision["quote_id"] == quote["id"]
        result_rows.append((quote["supplier"], row["group"] or "—", row["price_rank"], quote["currency"] or UNVERIFIED,
                            amount(quote["unit_price"]), amount(row["purchase_qty"]), amount(row["excess_qty"]),
                            amount(row["quoted_subtotal"]), day(delivery) or UNVERIFIED,
                            UNVERIFIED if not delivery else "Meets date" if day(delivery) <= day(req["required_date"]) else "Late",
                            row["status"], "; ".join([*row["issues"], *row["risks"]]), "Yes" if selected else "—",
                            decision["rationale"] if selected else "—"))
    table(results, ("Supplier", "Comparison group", "Rank within group", "Currency", f"Unit Price / {uom}",
                    f"Purchase Qty ({uom})", f"MOQ Excess ({uom})", "Quote subtotal", date_label, date_check,
                    "Eligibility", "Exclusions and risks", "Selected", "Buyer rationale"),
          result_rows, (23, 31, 14, 12, 19, 16, 15, 20, 22, 18, 17, 41, 12, 51),
          money_columns=(5, 8), currency_column=4)
    table(notes, ("Topic", "Assumption or limitation"), [
        ("Source", "Synthetic examples are labeled SYNTHETIC. Manual RFQs and revisions are USER_ENTERED and are not independently verified."),
        ("Currency", "No exchange rates are used. Amounts retain their quoted currency. No cross-currency ranking."),
        ("Commercial terms", "Rankings require the same currency, Incoterm, named delivery location and payment terms."),
        ("Timing", "The estimate uses the assumed PO date plus quoted calendar days at the named location. EXW indicates supplier readiness. International delivery is unverified. Offer validity uses the saved comparison date."),
        ("Costs", "Freight, customs and other landed-cost inputs are unavailable. Quote subtotal equals unit price × max(required quantity, MOQ)."),
        ("Selection", "The buyer selects an offer after reviewing specs, timing, overbuy and risks. Different MOQ quantities can change the initial purchasing commitment. Subtotal differences across quantities do not measure like-for-like unit cost or landed cost."),
        ("Evidence", "Only active revisions are compared. Eligibility and rationale are a snapshot of the saved decision context."),
        ("Workflow", "Sent and Awarded are RFQ tracking statuses. The application does not email suppliers or create purchase orders."),
        ("Excel precision", "Numbers beyond Excel’s 15 significant digits are displayed as exact text."),
    ], (25, 76))
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()
