import os
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..lineage import DataLineage, erp_classification, record_checks, snapshot_freshness
from ..mvp.database import DEMO_DATE
from ..mvp.models import Inventory, Product
from .config import IntegrationError, erpnext_scope, integration_path
from .storage import SnapshotStore


def snapshot_metadata(site, company, run, latest):
    return {
        "source": "erpnext", "source_site": site, "company": company,
        "snapshot_id": run["id"] if run else None,
        "synchronized_at": run["finished_at"] if run else None,
        "currency": run["currency"] if run else None,
        "stale": bool(run and latest["id"] != run["id"]),
    }


def erpnext_page(demo_path, site, configured_company, *, policies=False, sku=None,
                 warehouse=None, offset=0, limit=100, snapshot_id=None):
    store = SnapshotStore(integration_path(demo_path))
    run, latest, total, rows = store.page(
        site, configured_company, policies=policies, sku=sku, warehouse=warehouse,
        offset=offset, limit=limit, snapshot_id=snapshot_id,
    )
    for row in rows:
        if policies:
            row.update(safety_stock=row["item"]["safety_stock"], safety_stock_scope="item")
        else:
            actual, reserved = row["actual_qty"], row["reserved_stock"]
            row["unreserved_on_hand_qty"] = (
                str(Decimal(actual) - Decimal(reserved))
                if actual is not None and reserved is not None else None
            )
    return dict(snapshot_metadata(site, configured_company, run, latest), items=rows, total=total)


def demo_page(engine, policies, sku, warehouse, offset, limit):
    query = select(Inventory, Product).join(Product)
    if sku is not None:
        query = query.where(Inventory.sku == sku)
    if warehouse is not None:
        query = query.where(Inventory.warehouse == warehouse)
    with Session(engine) as session:
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.execute(query.order_by(Inventory.sku, Inventory.warehouse).offset(offset).limit(limit))
        items = []
        for row, product in rows:
            record = dict(sku=row.sku, warehouse_id=row.warehouse, stock_uom=None)
            if policies:
                record.update(safety_stock=str(row.safety_stock), safety_stock_scope="warehouse",
                              reorder_point=str(row.reorder_level), reorder_qty=None)
            else:
                record.update(product=product.name, category=product.category,
                              available_qty=str(row.available), actual_qty=None,
                              projected_qty=None, reserved_stock=None, unreserved_on_hand_qty=None)
            items.append(record)
    return {
        "source": "demo", "company": None, "snapshot_id": f"demo-{DEMO_DATE}",
        "synchronized_at": None, "as_of_date": DEMO_DATE, "stale": False,
        "total": total, "items": items,
    }


def inventory_router(engine, demo_path):
    router = APIRouter()

    def page(policies, sku, warehouse, company, offset, limit, *, source=None, snapshot_id=None):
        source = source or os.environ.get("LINVANTA_INVENTORY_SOURCE", "demo")
        try:
            if source == "demo":
                result = demo_page(engine, policies, sku, warehouse, offset, limit)
                if company is not None:
                    result.update(items=[], total=0)
            elif source == "erpnext":
                site, configured_company = erpnext_scope()
                if company is not None and company != configured_company:
                    raise HTTPException(404, detail="company_not_found")
                result = erpnext_page(demo_path, site, configured_company, policies=policies,
                                      sku=sku, warehouse=warehouse, offset=offset, limit=limit, snapshot_id=snapshot_id)
            else:
                raise IntegrationError("invalid_inventory_source")
        except IntegrationError as error:
            raise HTTPException(503, detail={"source": source, "code": str(error)}) from None
        if source == "erpnext":
            stamp = datetime.fromisoformat(result["synchronized_at"])
            result["lineage"] = DataLineage(
                domain="erpnext", source="ERPNext inventory cache", dataset=integration_path(demo_path).name,
                classification=erp_classification(configured_company), company=configured_company,
                currency=result["currency"], snapshot_id=result["snapshot_id"], extracted_at=stamp,
                freshness=snapshot_freshness(stamp, is_latest=not result["stale"]),
                record_count=result["total"], record_unit="reorder policies" if policies else "inventory positions",
            )
            if not policies:
                result["data_quality"] = record_checks(
                    result["items"], keys=("sku", "warehouse_id"), required=("stock_uom", "actual_qty"),
                )
        return dict(result, offset=offset, limit=limit)

    @router.get("/api/erpnext/inventory/{resource}")
    def workspace_inventory(
        resource: Literal["balances", "reorder-policies"],
        sku: str | None = None, warehouse: str | None = None, company: str | None = None,
        offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=500)] = 100,
        snapshot_id: Annotated[int | None, Query(gt=0, le=9223372036854775807)] = None,
    ):
        return page(resource == "reorder-policies", sku, warehouse, company, offset, limit,
                    source="erpnext", snapshot_id=snapshot_id)

    @router.get("/api/inventory/balances")
    def balances(
        sku: str | None = None, warehouse: str | None = None, company: str | None = None,
        offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ):
        return page(False, sku, warehouse, company, offset, limit)

    @router.get("/api/inventory/reorder-policies")
    def reorder_policies(
        sku: str | None = None, warehouse: str | None = None, company: str | None = None,
        offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ):
        return page(True, sku, warehouse, company, offset, limit)

    @router.get("/api/integrations/erpnext/inventory/status")
    def status():
        try:
            site, company = erpnext_scope()
        except IntegrationError:
            return {"source": "erpnext", "company": None, "snapshot_id": None,
                    "synchronized_at": None, "state": "not_configured"}
        try:
            latest, run = SnapshotStore(integration_path(demo_path)).status(site, company)
        except IntegrationError as error:
            raise HTTPException(503, detail={"source": "erpnext", "code": str(error)}) from None
        return dict(snapshot_metadata(site, company, run, latest),
                    state=latest["state"] if latest else "never_synced",
                    last_attempt=dict(latest) if latest else None)

    return router
