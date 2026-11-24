import logging
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from .models import Base, Demand, Inventory, Product, PurchaseOrder, Shipment, Supplier

DEMO_DATE = "2026-11-01"
DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "simulation.sqlite3"
logger = logging.getLogger(__name__)


def open_database(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def enable_integrity(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")

    return engine


def migrate(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
        if version == 1:
            return
        if version != 0:
            raise RuntimeError(f"Unsupported database schema version {version}")
        Base.metadata.create_all(connection)
        with Session(bind=connection) as session:
            seed(session)
            session.flush()
        connection.exec_driver_sql("PRAGMA user_version = 1")
        logger.info("Initialized simulated supply chain database")


def seed(session):
    session.add_all([
        Supplier(id=1, name="Rhein Motion", location="德国 · 汉堡", lead_days=12),
        Supplier(id=2, name="Kansai Components", location="日本 · 大阪", lead_days=8),
        Supplier(id=3, name="Penang Circuits", location="马来西亚 · 槟城", lead_days=6),
        Product(sku="MTR-01", name="伺服电机", category="动力"),
        Product(sku="PCB-02", name="控制板", category="电子"),
        Product(sku="BRG-03", name="轴承", category="机械"),
    ])
    session.flush()
    session.add_all([
        Inventory(sku="MTR-01", warehouse="上海", available=30, safety_stock=25, reorder_level=45),
        Inventory(sku="MTR-01", warehouse="苏州", available=15, safety_stock=20, reorder_level=30),
        Inventory(sku="PCB-02", warehouse="上海", available=160, safety_stock=35, reorder_level=75),
        Inventory(sku="BRG-03", warehouse="苏州", available=90, safety_stock=25, reorder_level=50),
        PurchaseOrder(id=1001, supplier_id=1, sku="MTR-01", quantity=100, unit_cost_cents=12000, due_day=4),
        PurchaseOrder(id=1002, supplier_id=3, sku="PCB-02", quantity=220, unit_cost_cents=4500, due_day=-1),
        PurchaseOrder(id=1003, supplier_id=2, sku="BRG-03", quantity=150, unit_cost_cents=2800, due_day=10),
        PurchaseOrder(id=1004, supplier_id=1, sku="MTR-01", quantity=80, unit_cost_cents=12000, due_day=-11, received_day=-8),
        PurchaseOrder(id=1005, supplier_id=2, sku="BRG-03", quantity=120, unit_cost_cents=2800, due_day=-8, received_day=-9),
    ])
    for sku, daily_units in [("MTR-01", 10), ("PCB-02", 18), ("BRG-03", 12)]:
        session.add_all(Demand(sku=sku, day=day, units=daily_units + day % 5 - 2) for day in range(-30, 0))
    session.flush()
    session.add_all([
        Shipment(id=1, order_id=1001, origin="汉堡", expected_day=4),
        Shipment(id=2, order_id=1002, origin="槟城", expected_day=3),
    ])
