from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..agent.routes import assistant_router
from ..erpnext_kpis.routes import kpi_router
from ..inventory.routes import inventory_router
from ..lineage import DataLineage, coverage
from ..olist.routes import olist_router
from ..mrp.routes import router as mrp_router
from ..procurement_intelligence.rfq_routes import rfq_router
from ..procurement_intelligence.routes import router as procurement_intelligence_router
from ..inventory_optimization.routes import router as optimization_router
from .database import DEFAULT_PATH, DEMO_DATE, migrate, open_database
from .repository import load_snapshot
from .service import calendar_day, historical_demand, overview, simulate


class ScenarioRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=32)
    event: Literal["supplier_delay", "demand_increase", "shipment_delay"]
    magnitude: int = Field(ge=1, le=100)
    target_id: int | None = Field(default=None, gt=0)


def create_app(database_path: Path = DEFAULT_PATH):
    engine = open_database(database_path)

    @asynccontextmanager
    async def lifespan(_):
        migrate(engine)
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="Supply Chain Intelligence", lifespan=lifespan)

    def demo_lineage(snapshot):
        start, end = coverage(date.fromisoformat(calendar_day(row.day))
                              for row in historical_demand(snapshot))
        return DataLineage(
            domain="demo", source="Demo fixtures", dataset=database_path.name,
            classification="SYNTHETIC", freshness="fixture", as_of=DEMO_DATE,
            coverage_start=start, coverage_end=end, coverage_basis="Synthetic demand dates",
            record_count=sum(len(rows) for rows in snapshot.values()), record_unit="fixture rows",
        )

    @app.get("/api/demo/overview")
    @app.get("/api/overview")
    def get_overview():
        with Session(engine) as session:
            snapshot = load_snapshot(session)
            result = overview(snapshot)
            return result | {"lineage": demo_lineage(snapshot)}

    @app.post("/api/demo/scenario")
    @app.post("/api/scenario")
    def run_scenario(request: ScenarioRequest):
        with Session(engine) as session:
            try:
                snapshot = load_snapshot(session)
                result = simulate(snapshot, **request.model_dump())
                return result | {"lineage": demo_lineage(snapshot)}
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error

    app.include_router(inventory_router(engine, database_path))
    app.include_router(olist_router())
    app.include_router(kpi_router())
    app.include_router(assistant_router(database_path))
    app.include_router(mrp_router)
    app.include_router(procurement_intelligence_router)
    app.include_router(rfq_router(database_path.with_name("rfq.sqlite3")))
    app.include_router(optimization_router)

    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))

    return app
