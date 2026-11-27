"""Stateless comparison of synthetic RFQ offers, separate from historical sourcing."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1, max_length=160)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)]
UnitPrice = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=6)]
Unit = Literal["Nos", "Kg", "Meter"]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Incoterm = Literal["EXW", "FCA", "CPT", "CIP", "DAP", "DPU", "DDP", "FAS", "FOB", "CFR", "CIF"]


class RfqModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Requirement(RfqModel):
    buyer_part_number: Text
    description: Text
    drawing_revision: Text
    quantity: Quantity
    uom: Unit
    required_date: date

    @model_validator(mode="after")
    def validate_uom(self):
        if self.uom == "Nos" and self.quantity % 1:
            raise ValueError("Required quantity must be whole units for Nos")
        return self


class Quotation(RfqModel):
    id: Text
    supplier: Text
    supplier_part_number: Text | None = None
    drawing_revision: Text | None = None
    specification: Literal["confirmed", "unconfirmed", "mismatched"] = "unconfirmed"
    unit_price: UnitPrice | None = None
    currency: Currency | None = None
    moq: Quantity | None = None
    lead_days: Annotated[int, Field(ge=0, le=3650)] | None = None
    payment_terms: Text | None = None
    incoterm: Incoterm | None = None
    delivery_location: Text | None = None
    valid_through: date | None = None


class Decision(RfqModel):
    quote_id: Text
    rationale: Annotated[str, Field(min_length=1, max_length=1000)]


class Comparison(RfqModel):
    requirement: Requirement
    as_of: date = Field(le=date.max - timedelta(days=3650))
    quotations: list[Quotation] = Field(max_length=50)
    decision: Decision | None = None

    @model_validator(mode="after")
    def validate_quotations(self):
        if len({quote.id for quote in self.quotations}) != len(self.quotations):
            raise ValueError("Quotation IDs must be unique")
        if self.requirement.uom == "Nos" and any(quote.moq is not None and quote.moq % 1 for quote in self.quotations):
            raise ValueError("MOQ must be whole units for Nos")
        return self


def compare(request: Comparison):
    requirement = request.requirement
    results = []
    groups = {}
    for quote in request.quotations:
        exclusions, unverified, risks = [], [], []
        if quote.specification == "mismatched" or (
            quote.drawing_revision is not None and quote.drawing_revision != requirement.drawing_revision
        ):
            exclusions.append("Specification or drawing revision does not match")
        elif quote.specification != "confirmed" or quote.drawing_revision is None:
            unverified.append("Specification or drawing revision is unconfirmed")
        if quote.valid_through is not None and quote.valid_through < request.as_of:
            exclusions.append("Quotation expired before the comparison date")

        eta = request.as_of + timedelta(days=quote.lead_days) if quote.lead_days is not None else None
        if eta is not None and eta > requirement.required_date:
            exclusions.append("Quoted lead time would miss the required delivery date")

        fields = {
            "supplier_part_number": "supplier part number",
            "unit_price": "unit price",
            "currency": "currency",
            "moq": "MOQ",
            "lead_days": "lead time",
            "payment_terms": "payment terms",
            "incoterm": "Incoterm",
            "delivery_location": "delivery location",
            "valid_through": "quotation validity",
        }
        unverified.extend(f"Missing {label}" for field, label in fields.items() if getattr(quote, field) is None)

        purchase_qty = max(requirement.quantity, quote.moq) if quote.moq is not None else None
        excess_qty = purchase_qty - requirement.quantity if purchase_qty is not None else None
        subtotal = purchase_qty * quote.unit_price if purchase_qty is not None and quote.unit_price is not None else None
        if excess_qty:
            risks.append("MOQ exceeds the requirement; subtotal includes the extra units")

        status = "EXCLUDED" if exclusions else "UNVERIFIED" if unverified else "COMPARABLE"
        row = {
            "quote_id": quote.id,
            "status": status,
            "issues": exclusions + [f"UNVERIFIED: {issue}" for issue in unverified],
            "risks": risks,
            "estimated_delivery_date": eta,
            "purchase_qty": str(purchase_qty) if purchase_qty is not None else None,
            "excess_qty": str(excess_qty) if excess_qty is not None else None,
            "quoted_subtotal": str(subtotal) if subtotal is not None else None,
            "group": None,
            "price_rank": None,
        }
        if status == "COMPARABLE":
            terms = (quote.currency, quote.incoterm, quote.delivery_location, quote.payment_terms)
            key = tuple(" ".join(value.casefold().split()) for value in terms)
            group = groups.setdefault(key, {"label": " · ".join(terms), "offers": []})
            row["group"] = group["label"]
            group["offers"].append((subtotal, row))
        results.append(row)

    for group in groups.values():
        offers = group["offers"]
        if len(offers) > 1:
            ranks = {price: rank for rank, price in enumerate(sorted({price for price, _ in offers}), 1)}
            for price, row in offers:
                row["price_rank"] = ranks[price]

    if request.decision:
        if not any(row["quote_id"] == request.decision.quote_id and row["status"] == "COMPARABLE" for row in results):
            raise ValueError("Select a comparable quotation before recording your rationale")
    return {"classification": "SYNTHETIC", "results": results, "decision": request.decision}


def demo():
    common = {
        "drawing_revision": "Rev B", "specification": "confirmed", "currency": "USD",
        "payment_terms": "30% deposit, 70% before shipment", "incoterm": "FOB",
        "delivery_location": "Ningbo", "valid_through": "2026-06-30",
    }
    return {
        "as_of": "2026-06-01",
        "requirement": {
            "buyer_part_number": "SYN-AUTO-104", "description": "Front stabilizer link assembly",
            "drawing_revision": "Rev B", "quantity": "100", "uom": "Nos", "required_date": "2026-07-10",
        },
        "quotations": [
            {**common, "id": "A", "supplier": "Supplier A", "supplier_part_number": "SYN-A-104",
             "unit_price": "8.50", "moq": "150", "lead_days": 24},
            {**common, "id": "B", "supplier": "Supplier B", "supplier_part_number": "SYN-B-104",
             "unit_price": "9.00", "moq": "100", "lead_days": 28},
            {**common, "id": "C", "supplier": "Supplier C", "supplier_part_number": "SYN-C-104",
             "drawing_revision": None, "specification": "unconfirmed", "unit_price": "8.60",
             "moq": "100", "lead_days": 21},
        ],
    }


def automotive_demo():
    """Fixed, reproducible portfolio case, independent of the comparison preview."""
    common = {
        "drawing_revision": "Rev B", "specification": "confirmed", "currency": "USD",
        "payment_terms": "30% deposit, 70% before shipment", "incoterm": "EXW",
        "delivery_location": "Suzhou, China", "valid_through": "2026-12-10",
    }
    return {
        "as_of": "2026-11-27",
        "requirement": {
            "buyer_part_number": "AUTO-BRACKET-001",
            "description": "SYNTHETIC RFQ-ACCEPT-2026-001 · Automotive mounting brackets",
            "drawing_revision": "Rev B", "quantity": "100", "uom": "Nos",
            "required_date": "2026-12-20",
        },
        "quotations": [
            {**common, "id": "A", "supplier": "Supplier A", "supplier_part_number": "SYN-BRACKET-A",
             "unit_price": "8.50", "moq": "150", "lead_days": 20},
            {**common, "id": "B", "supplier": "Supplier B", "supplier_part_number": "SYN-BRACKET-B",
             "unit_price": "9.00", "moq": "100", "lead_days": 15},
            {**common, "id": "C", "supplier": "Supplier C", "supplier_part_number": "SYN-BRACKET-C",
             "drawing_revision": "Rev A", "specification": "unconfirmed",
             "unit_price": "8.60", "moq": "100", "lead_days": 12},
        ],
    }
