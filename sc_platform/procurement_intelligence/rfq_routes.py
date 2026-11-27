"""Persistent RFQ endpoints, separate from the existing comparison preview."""
import sqlite3
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response

from .rfq import Decision, Quotation, automotive_demo
from .rfq_store import Details, RfqStore, StatusChange, StoreError

Version = Annotated[int, Query(ge=1)]


def invoke(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except StoreError as error:
        raise HTTPException(error.status, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except (sqlite3.Error, OSError) as error:
        raise HTTPException(503, "RFQ storage is unavailable") from error


def rfq_router(path: Path):
    router = APIRouter(prefix="/api/procurement/rfq/records", tags=["RFQ workspace"])
    store = RfqStore(path)

    @router.get("")
    def records():
        return invoke(store.list)

    @router.post("", status_code=201)
    def create(payload: Details):
        return invoke(store.create, payload)

    @router.post("/demo", status_code=201)
    def create_demo():
        sample = automotive_demo()
        quotes = [Quotation.model_validate(quote) for quote in sample["quotations"]]
        payload = Details(requirement=sample["requirement"], as_of=sample["as_of"],
                          expected_suppliers=[quote.supplier for quote in quotes])
        return invoke(store.create, payload, quotes, source="SYNTHETIC")

    @router.get("/{rfq_id}")
    def detail(rfq_id: str):
        return invoke(store.get, rfq_id)

    @router.put("/{rfq_id}")
    def update(rfq_id: str, payload: Details, version: Version):
        return invoke(store.edit, rfq_id, version, payload)

    @router.post("/{rfq_id}/quotations", status_code=201)
    def add_quote(rfq_id: str, payload: Quotation, version: Version):
        return invoke(store.save_quote, rfq_id, version, payload)

    @router.put("/{rfq_id}/quotations/{quote_id}")
    def revise_quote(rfq_id: str, quote_id: str, payload: Quotation, version: Version):
        return invoke(store.save_quote, rfq_id, version, payload, quote_id=quote_id)

    @router.delete("/{rfq_id}/quotations/{quote_id}")
    def archive_quote(rfq_id: str, quote_id: str, version: Version):
        return invoke(store.remove_quote, rfq_id, version, quote_id)

    @router.put("/{rfq_id}/decision")
    def decide(rfq_id: str, payload: Decision, version: Version):
        return invoke(store.decide, rfq_id, version, payload)

    @router.put("/{rfq_id}/status")
    def status(rfq_id: str, payload: StatusChange, version: Version):
        return invoke(store.change_status, rfq_id, version, payload.status)

    @router.post("/{rfq_id}/archive")
    def archive(rfq_id: str, version: Version):
        return invoke(store.archive, rfq_id, version)

    @router.get("/{rfq_id}/export.xlsx")
    def export(rfq_id: str):
        rfq = invoke(store.get, rfq_id)
        from .rfq_excel import workbook_bytes

        return Response(workbook_bytes(rfq), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{rfq["id"]}.xlsx"'})

    return router
