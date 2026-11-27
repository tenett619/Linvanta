from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from sc_platform.mvp.api import create_app


@pytest.fixture
def rfq_client(tmp_path):
    path = tmp_path / "demo.sqlite3"
    with TestClient(create_app(path)) as client:
        data = client.get("/api/procurement/rfq/demo").json()
        before = path.read_bytes()
        yield client, data
        assert path.read_bytes() == before


def compare(client, data):
    return client.post("/api/procurement/rfq/compare", json=data)


def test_demo_compares_moq_subtotals_and_records_buyer_decision(rfq_client):
    client, data = rfq_client
    data["decision"] = {"quote_id": "B", "rationale": "100 units by need date, no overbuy"}
    response = compare(client, data)
    assert response.status_code == 200, response.text
    output = response.json()
    assert output["classification"] == "SYNTHETIC"
    a, b, c = output["results"]
    assert (a["status"], a["purchase_qty"], a["excess_qty"], a["price_rank"]) == ("COMPARABLE", "150", "50", 2)
    assert Decimal(a["quoted_subtotal"]) == Decimal("1275")
    assert a["risks"]
    assert (b["status"], b["excess_qty"], b["price_rank"], b["estimated_delivery_date"]) == ("COMPARABLE", "0", 1, "2026-06-29")
    assert Decimal(b["quoted_subtotal"]) == Decimal("900")
    assert c["status"] == "UNVERIFIED" and c["price_rank"] is None and c["issues"]
    assert "landed_cost" not in b
    assert output["decision"] == data["decision"]
    data.pop("decision")
    assert compare(client, data).json()["decision"] is None


def test_different_currencies_without_approved_exchange_rate_are_not_ranked_together(rfq_client):
    client, data = rfq_client
    data["quotations"][1].update(currency="CNY", unit_price="63.21")
    a, b, _ = compare(client, data).json()["results"]
    assert a["group"].startswith("USD") and b["group"].startswith("CNY")
    assert a["price_rank"] is None and b["price_rank"] is None
    assert Decimal(b["quoted_subtotal"]) == Decimal("6321")


def test_expired_late_and_wrong_revision_are_excluded(rfq_client):
    client, data = rfq_client
    a, b, c = data["quotations"]
    a.update(valid_through="2026-05-31")
    b.update(lead_days=70)
    c.update(specification="confirmed", drawing_revision="Rev A")
    response = compare(client, data)
    assert response.status_code == 200
    rows = response.json()["results"]
    for row, reason in zip(rows, ("expired", "miss the required", "does not match"), strict=True):
        assert row["status"] == "EXCLUDED" and row["price_rank"] is None
        assert reason in row["issues"][0]
    data["decision"] = {"quote_id": "C", "rationale": "Cheaper"}
    assert compare(client, data).status_code == 422


def test_incompatible_terms_and_missing_information(rfq_client):
    client, data = rfq_client
    data["quotations"][1].update(incoterm="FCA", payment_terms="Net 30")
    data["quotations"][2].update(moq=None, unit_price=None, lead_days=None)
    a, b, c = compare(client, data).json()["results"]
    assert a["group"] != b["group"]
    assert a["price_rank"] is None and b["price_rank"] is None
    assert c["status"] == "UNVERIFIED" and c["quoted_subtotal"] is None
    assert "UNVERIFIED: Missing MOQ" in c["issues"]


@pytest.mark.parametrize("changes", [
    {"unit_price": "-1"}, {"currency": "USD/CNY"}, {"moq": "3.5"},
    {"lead_days": 3.5}, {"valid_through": "2026-02-30"}, {"id": "B"},
])
def test_invalid_quotation_returns_validation_error(rfq_client, changes):
    client, data = rfq_client
    data["quotations"][0].update(changes)
    assert compare(client, data).status_code == 422


def test_empty_rationale_and_unknown_quote_cannot_be_recorded(rfq_client):
    client, data = rfq_client
    for quote_id, rationale in (("B", "  "), ("absent", "Reason")):
        data["decision"] = {"quote_id": quote_id, "rationale": rationale}
        assert compare(client, data).status_code == 422
