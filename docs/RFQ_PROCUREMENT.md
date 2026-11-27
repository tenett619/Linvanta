# Automotive RFQ comparison

Open **Manufacturing MRP → Procurement Intelligence → RFQ Management & Quotation Comparison**. The RFQ workspace is available as soon as planning options load. It can be used before calculating an MRP preview. MRP uses forecast and firm demand, BOMs, inventory and scheduled receipts to suggest component purchases. The buyer can use those suggestions to inform a new RFQ and must enter its requirements explicitly.

The RFQ interface and exported Excel workbook use English. The language
selector applies to the separate Demo dashboard.

## Reproduce the synthetic example

Select **Load synthetic automotive RFQ**. This creates an independent Draft record with three Revision 1 quotations. To demonstrate manual entry, select **New RFQ**, enter the same requirement, and use **Add quotation** for each offer. The example represents fictional automotive sourcing and contains no CILCO or other company transaction data.

- Buyer part `AUTO-BRACKET-001`, reference `RFQ-ACCEPT-2026-001`, 100 PCS, Rev B, required date December 20, 2026.
- Assumed PO/comparison date November 27, 2026. Illustrative quotation validity through December 10, 2026.
- All offers are USD, EXW Suzhou, China, with 30% deposit and 70% before shipment.

| Supplier | Drawing | Lead time | Estimated EXW ready date | Unit price | MOQ | Buy | Overbuy | Quoted subtotal | Result |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| A | Rev B confirmed | 20 days | 2026-12-17 | USD 8.50 | 150 | 150 | 50 | USD 1,275.00 | Comparable |
| B | Rev B confirmed | 15 days | 2026-12-12 | USD 9.00 | 100 | 100 | 0 | USD 900.00 | Comparable |
| C | Rev A | 12 days | 2026-12-09 | USD 8.60 | 100 | 100 | 0 | USD 860.00 | Excluded for drawing mismatch |

Supplier B meets the quantity and drawing requirements and has an earlier estimated readiness date than A. The quoted purchasing commitment is USD 375 lower because the offers cover different quantities. Under EXW, the dates estimate supplier readiness at the named location. International transit, freight, customs and delivery to the buyer remain unverified.

## Comparison and control

The calculator sets purchase quantity to the greater of required quantity or MOQ. Overbuy is the difference from required quantity. The quoted subtotal is purchase quantity multiplied by unit price. The app groups eligible offers by currency, Incoterm, named location and payment terms and ranks subtotals within each group only. An offer alone in its group receives no rank. Currency conversion and landed-cost estimates are outside the calculation.

An incompatible drawing, expired offer or estimated date after the requirement excludes the quote. An unconfirmed drawing or missing required commercial evidence marks an otherwise eligible quote **UNVERIFIED**. Buyer-entered information and confirmations are recorded as entered. External verification is a separate buyer responsibility.

1. Move through **Draft → Sent → Quotes Received → Evaluated** as milestones are reached. **Sent** records the buyer’s status and sends no message.
2. Pick a comparable quote, enter an explanation and select **Save buyer decision**. A revised or removed offer can require re-evaluation and invalidates an affected award. **Quotation revision history** preserves active and superseded versions.
3. Mark the RFQ **Awarded**, then **Closed**. Reopen it for viewing by enabling **Include closed and archived RFQs**. Awarding records the decision in Linvanta.
4. Download **Export to Excel**. The workbook has RFQ Summary, Supplier Quotations, Comparison Results, and Assumptions & Limitations sheets. It includes revisions, comparison assumptions and the recorded rationale.

## Data and API boundaries

| Data | What it represents |
| --- | --- |
| Demo and preloaded RFQ | Separate explicitly synthetic examples |
| Historical procurement evidence | Past transactions in the synthetic manufacturing cohort, used for supplier and sourcing previews |
| Published forecast outputs | Frozen model predictions used for planning |
| Buyer-entered quotes | Local RFQ records, with provenance and validation status |

FastAPI stores RFQ records and immutable quote revisions in a dedicated SQLite file, `data/rfq.sqlite3` on the default standalone configuration. The file is created on first RFQ access and is ignored by Git. Records persist when the same local data directory is reused. The backend uses optimistic version checks to reject stale updates. Review and award actions create no purchase orders and make no ERPNext requests. This local portfolio workspace lacks user authentication and tenant isolation. Use synthetic records.

The API base is `/api/procurement/rfq/records`. Use GET/POST for list/create and POST `/demo` to seed an example. Record routes support GET/PUT, POST/PUT/DELETE for active quotations and revisions, PUT for `/decision` and `/status`, POST for `/archive`, and GET `/export.xlsx`. Existing record mutations take a `version` query parameter. Stateless demonstration and comparison remain available at `GET /api/procurement/rfq/demo` and `POST /api/procurement/rfq/compare`.
