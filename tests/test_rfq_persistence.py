import sqlite3
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from sc_platform.mvp.api import create_app
from sc_platform.procurement_intelligence.rfq import demo

BASE = "/api/procurement/rfq/records"


def mutate(client, method, record, suffix, payload=None):
    return client.request(method, f'{BASE}/{record["id"]}{suffix}', params={"version": record["version"]}, json=payload)


def demo_record(client):
    response = client.post(BASE + "/demo")
    assert response.status_code == 201
    return response.json()


def advance(client, record, status):
    response = mutate(client, "PUT", record, "/status", {"status": status})
    assert response.status_code == 200, response.text
    return response.json()


def test_multiple_manual_rfqs_and_quotations_survive_app_recreation(tmp_path):
    demo_path = tmp_path / "simulation.sqlite3"
    with TestClient(create_app(demo_path)) as client:
        original = demo_path.read_bytes()
        missing = demo()["requirement"]
        body = {"requirement": missing, "as_of": "2026-06-01", "expected_suppliers": ["Supplier A", "Other"]}
        first = client.post(BASE, json=body).json()
        second = client.post(BASE, json=body).json()
        assert first["id"] != second["id"]
        assert first["source"] == "USER_ENTERED" and first["missing_suppliers"] == ["Supplier A", "Other"]
        for quote in demo()["quotations"][:2]:
            response = mutate(client, "POST", first, "/quotations", quote)
            assert response.status_code == 201
            first = response.json()
        assert first["quote_count"] == 2 and first["missing_suppliers"] == ["Other"]
        chosen = first["quotations"][0]["quotation"]["id"]
        response = mutate(client, "PUT", first, "/decision", {"quote_id": chosen, "rationale": "Meets the drawing"})
        assert response.status_code == 200
        first = response.json()
        assert demo_path.read_bytes() == original
    with TestClient(create_app(demo_path)) as client:
        assert len(client.get(BASE).json()) == 2
        assert client.get(f'{BASE}/{first["id"]}').json() == first
        assert first["decision"]["rationale"] == "Meets the drawing"
        archived = mutate(client, "POST", second, "/archive").json()
        assert archived["archived_at"]
        assert mutate(client, "PUT", archived, "", body).status_code == 409


def test_revision_preserves_history_invalidates_award_and_is_atomic(tmp_path):
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
        record = demo_record(client)
        for status in ("Sent", "Quotes Received", "Evaluated"):
            record = advance(client, record, status)
        assert mutate(client, "PUT", record, "/status", {"status": "Awarded"}).status_code == 409
        record = mutate(client, "PUT", record, "/decision", {"quote_id": "B", "rationale": "No overbuy"}).json()
        record = advance(client, record, "Awarded")
        assert record["awarded_supplier"] == "Supplier B"
        quote = dict(next(q["quotation"] for q in record["quotations"] if q["quotation"]["id"] == "B"), unit_price="8.75")
        invalid = mutate(client, "PUT", record, "/quotations/B", dict(quote, moq="2.5"))
        assert invalid.status_code == 422
        assert client.get(f'{BASE}/{record["id"]}').json() == record
        changed = mutate(client, "PUT", record, "/quotations/B", quote).json()
        assert changed["decision"]["state"] == "needs_review"
        assert changed["status"] == "Quotes Received" and changed["awarded_supplier"] is None
        versions = [row for row in changed["history"] if row["quotation"]["id"] == "B"]
        assert [(r["revision"], r["active"], r["quotation"]["unit_price"]) for r in versions] == [(2, True, "8.75"), (1, False, "9.00")]
        assert versions[0]["recorded_at"] > versions[1]["recorded_at"]
        assert next(r for r in changed["results"] if r["quote_id"] == "B")["quoted_subtotal"] == "875.00"
        assert mutate(client, "PUT", record, "/quotations/B", quote).status_code == 409
        removed = mutate(client, "DELETE", changed, "/quotations/B").json()
        assert len(removed["quotations"]) == 2 and len(removed["history"]) == 4
        assert removed["missing_suppliers"] == ["Supplier B"]


def test_status_sequence_close_and_archive(tmp_path):
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
        record = demo_record(client)
        assert mutate(client, "PUT", record, "/status", {"status": "Evaluated"}).status_code == 409
        for status in ("Sent", "Quotes Received", "Evaluated"):
            record = advance(client, record, status)
        record = mutate(client, "PUT", record, "/decision", {"quote_id": "B", "rationale": "Confirmed spec"}).json()
        record = advance(client, record, "Awarded")
        record = advance(client, record, "Closed")
        assert record["awarded_supplier"] == "Supplier B"
        assert mutate(client, "PUT", record, "/decision", {"quote_id": "A", "rationale": "Change"}).status_code == 409
        record = mutate(client, "POST", record, "/archive").json()
        assert record["archived_at"] and record["status"] == "Closed"


def test_invalid_details_empty_quotes_and_missing_fields(tmp_path):
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
        body = {"requirement": demo()["requirement"], "as_of": "2026-06-01"}
        assert client.post(BASE, json=dict(body, expected_suppliers=["A", "a"])).status_code == 422
        record = client.post(BASE, json=body).json()
        record = advance(client, record, "Sent")
        assert mutate(client, "PUT", record, "/status", {"status": "Quotes Received"}).status_code == 409
        record = mutate(client, "POST", record, "/quotations", {"id": "new", "supplier": "Missing supplier data"}).json()
        assert record["results"][0]["status"] == "UNVERIFIED"
        assert mutate(client, "PUT", record, "", dict(body, requirement=dict(body["requirement"], uom="Kg"))).status_code == 422
        updated = mutate(client, "PUT", record, "", dict(body, as_of="2026-06-05")).json()
        assert updated["as_of"] == "2026-06-05"
        assert client.get(BASE + "/absent").status_code == 404


def test_foreign_database_refused_without_writes(tmp_path):
    target = tmp_path / "rfq.sqlite3"
    with sqlite3.connect(target) as db:
        db.execute("CREATE TABLE protected(value INTEGER)")
    before = target.read_bytes()
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
        assert client.get(BASE).status_code == 503
    assert target.read_bytes() == before


def test_excel_exports_values_history_styles_and_safe_text(tmp_path):
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
        record = demo_record(client)
        quote = dict(next(q["quotation"] for q in record["quotations"] if q["quotation"]["id"] == "B"), unit_price="8.75", supplier_part_number="=2+2")
        record = mutate(client, "PUT", record, "/quotations/B", quote).json()
        record = mutate(client, "PUT", record, "/decision", {"quote_id": "B", "rationale": "=HYPERLINK(\"https://example.org\")"}).json()
        response = client.get(f'{BASE}/{record["id"]}/export.xlsx')
        assert response.status_code == 200
        assert record["id"] + ".xlsx" in response.headers["Content-Disposition"]
        book = load_workbook(BytesIO(response.content))
        assert book.sheetnames == ["RFQ Summary", "Supplier Quotations", "Comparison Results", "Assumptions & Limitations"]
        assert all(s.freeze_panes == "A2" and s.auto_filter.ref for s in book)
        summary = dict(book["RFQ Summary"].values)
        assert summary["Selected supplier"] == "Supplier B"
        assert summary["Buyer decision rationale"].startswith("=HYPERLINK")
        rows = list(book["Supplier Quotations"].values)
        assert rows[2][:4] == ("Supplier B", "=2+2", 2, "Active")
        assert rows[3][2:4] == (1, "Historical")
        assert book["Supplier Quotations"]["G3"].number_format == '"USD" #,##0.00####'
        assert book["Supplier Quotations"]["O3"].is_date
        assert ("Supplier B", 875) in [(row[0], row[7]) for row in book["Comparison Results"].values]
        assert not any(c.data_type == "f" for sheet in book for row in sheet for c in row)
        book.close()


def test_export_displays_external_reference_and_units_without_changing_source(tmp_path):
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
        example = demo()
        original_description = "SYNTHETIC RFQ-ACCEPT-2026-001 · Mounting bracket"
        example["requirement"]["description"] = original_description
        record = client.post(BASE, json={"requirement": example["requirement"], "as_of": example["as_of"]}).json()
        id_before = record["id"]
        assert record["buyer_reference"] == "RFQ-ACCEPT-2026-001"
        assert record["display_description"] == "SYNTHETIC · Mounting bracket"
        assert record["requirement"]["description"] == original_description
        assert record["requirement"]["uom"] == "Nos"
        quote = dict(example["quotations"][1], incoterm="EXW", currency="USD")
        record = mutate(client, "POST", record, "/quotations", quote).json()
        assert record["id"] == id_before
        assert record["date_label"] == "Estimated Supplier Readiness Date"
        response = client.get(f'{BASE}/{id_before}/export.xlsx')
        book = load_workbook(BytesIO(response.content))
        summary = dict(book["RFQ Summary"].values)
        assert summary["RFQ Reference"] == "RFQ-ACCEPT-2026-001"
        assert summary["Internal Record ID"] == id_before
        assert summary["UOM"] == "PCS" and summary["Required quantity"] == 100
        offers, comparison = book["Supplier Quotations"], book["Comparison Results"]
        assert offers["C1"].value == "Quote Revision"
        assert offers["Q1"].value == "Drawing Revision"
        assert offers["I1"].value == "MOQ (PCS)"
        assert comparison["I1"].value == "Estimated Supplier Readiness Date"
        assert comparison["I2"].number_format == "yyyy-mm-dd"
        assert comparison["F2"].number_format == "#,##0"
        assert comparison["H2"].value == 900 and comparison["H2"].number_format == '"USD" #,##0.00####'
        book.close()
        current = client.get(f'{BASE}/{id_before}').json()
        assert current["requirement"]["uom"] == "Nos" and current["requirement"]["description"] == original_description
        next_record = mutate(client, "POST", current, "/quotations", example["quotations"][0]).json()
        assert next_record["date_label"] == "Estimated Date at Named Location"


def test_unassigned_reference_keeps_uuid_and_non_piece_units(tmp_path):
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
        requirement = dict(demo()["requirement"], uom="Kg", quantity="2.250",
                           description="RFQ-0123456789ABCDEF0123456789ABCDEF · Raw metal")
        record = client.post(BASE, json={"requirement": requirement, "as_of": "2026-06-01"}).json()
        assert record["buyer_reference"] is None
        assert record["display_description"] == requirement["description"]
        book = load_workbook(BytesIO(client.get(f'{BASE}/{record["id"]}/export.xlsx').content))
        summary = dict(book["RFQ Summary"].values)
        assert summary["RFQ Reference"] == "No external reference assigned"
        assert summary["Internal Record ID"] == record["id"] and summary["UOM"] == "Kg"
        assert summary["Required quantity"] == 2.25
        book.close()


def test_portfolio_automotive_demo_exact_inputs_and_comparison(tmp_path):
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
        record = demo_record(client)
        requirement = record["requirement"]
        assert record["source"] == "SYNTHETIC"
        assert record["buyer_reference"] == "RFQ-ACCEPT-2026-001"
        assert record["as_of"] == "2026-11-27"
        assert (requirement["quantity"], requirement["uom"], requirement["drawing_revision"],
                requirement["required_date"]) == ("100", "Nos", "Rev B", "2026-12-20")
        quotes = {row["quotation"]["id"]: row["quotation"] for row in record["quotations"]}
        assert [(q["drawing_revision"], q["lead_days"]) for q in quotes.values()] == [
            ("Rev B", 20), ("Rev B", 15), ("Rev A", 12),
        ]
        assert all((q["currency"], q["incoterm"], q["delivery_location"], q["payment_terms"], q["valid_through"])
                   == ("USD", "EXW", "Suzhou, China", "30% deposit, 70% before shipment", "2026-12-10")
                   for q in quotes.values())
        rows = {row["quote_id"]: row for row in record["results"]}
        assert [(r["status"], r["purchase_qty"], r["excess_qty"], r["quoted_subtotal"], r["price_rank"])
                for r in rows.values()] == [
            ("COMPARABLE", "150", "50", "1275.00", 2),
            ("COMPARABLE", "100", "0", "900.00", 1),
            ("EXCLUDED", "100", "0", "860.00", None),
        ]
        assert "Specification or drawing revision does not match" in rows["C"]["issues"]
        assert not record["decision"]
