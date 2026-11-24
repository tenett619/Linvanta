"""HTTP endpoints for ERPNext KPI metrics and definitions."""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder

from ..erpnext_analytics.load import OUTPUT
from ..lineage import DataLineage, check, coverage, erp_classification, record_checks, snapshot_freshness
from .data import SnapshotUnavailable, filter_options, read_snapshot
from .definitions import DEFINITIONS
from .engine import calculate
from .rules import Filters

FilterText = Annotated[str | None, Query(min_length=1, max_length=140)]


def kpi_router(path=OUTPUT):
    router = APIRouter(prefix="/api/erpnext/kpis", tags=["ERPNext KPIs"])

    @router.get("/definitions")
    def definitions():
        return {"definitions": DEFINITIONS}

    def unavailable(error):
        code = str(error)
        return HTTPException(404 if code == "snapshot_not_found" else 503, detail=code)

    @router.get("/filter-options")
    def options(company: FilterText = None, snapshot_id: Annotated[int | None, Query(gt=0, le=9223372036854775807)] = None):
        try:
            return filter_options(path, company, snapshot_id)
        except SnapshotUnavailable as error:
            raise unavailable(error) from None

    @router.get("")
    def metrics(
        company: FilterText = None, supplier: FilterText = None, item: FilterText = None,
        warehouse: FilterText = None, date_from: date | None = None, date_to: date | None = None,
        snapshot_id: Annotated[int | None, Query(gt=0, le=9223372036854775807)] = None, dashboard: bool = False,
    ):
        if date_from and date_to and date_from > date_to:
            raise HTTPException(422, detail="date_from must be on or before date_to")
        try:
            snapshot, data = read_snapshot(path, company=company, snapshot_id=snapshot_id)
        except SnapshotUnavailable as error:
            raise unavailable(error) from None
        result = calculate(data, snapshot, Filters(supplier, item, warehouse, date_from, date_to), dashboard=dashboard)
        orders = data["fact_purchase_orders"]
        start, end = coverage(row["transaction_date"] for row in orders)
        classification = erp_classification(snapshot["company"])
        result["lineage"] = DataLineage(
            domain="erpnext", source="ERPNext analytics", dataset=path.name, classification=classification,
            freshness=snapshot_freshness(snapshot["extracted_at"], is_latest=snapshot["is_latest"]),
            snapshot_id=snapshot["snapshot_id"], extracted_at=snapshot["extracted_at"],
            as_of=result["fulfillment_as_of"], coverage_start=start, coverage_end=end,
            coverage_basis="Published purchase order dates", company=snapshot["company"],
            currency=snapshot["currency"], record_count=len(orders), record_unit="published purchase orders",
        )
        if dashboard:
            positions = data["fact_inventory_snapshots"]
            result["data_quality"] = {
                "purchase_orders": record_checks(orders, keys=("name",), required=("supplier", "transaction_date"),
                                                 date_fields=("transaction_date", "schedule_date")),
                "inventory_positions": record_checks(
                    positions, keys=("item_code", "warehouse"), required=("actual_qty", "stock_uom"),
                    units={row["item_code"]: row["stock_uom"] for row in data["dim_item"]},
                ),
                "availability": [
                    check("historical_demand", "Representative historical sales or material consumption is unavailable",
                          None, unavailable=True),
                    check("shipment_events", "Shipment events and confirmed transportation ETAs are unavailable",
                          None, unavailable=True),
                ],
            }
        return jsonable_encoder(result, custom_encoder={Decimal: lambda value: format(value, "f")})

    return router
