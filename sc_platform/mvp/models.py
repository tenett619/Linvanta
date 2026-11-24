from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    location: Mapped[str]
    lead_days: Mapped[int]


class Product(Base):
    __tablename__ = "products"

    sku: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    category: Mapped[str]


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("sku", "warehouse"),
        CheckConstraint("available >= 0 AND safety_stock >= 0 AND reorder_level >= safety_stock"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"), index=True)
    warehouse: Mapped[str]
    available: Mapped[int]
    safety_stock: Mapped[int]
    reorder_level: Mapped[int]


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (CheckConstraint("quantity > 0 AND unit_cost_cents > 0"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"), index=True)
    quantity: Mapped[int]
    unit_cost_cents: Mapped[int]
    due_day: Mapped[int]
    received_day: Mapped[int | None]


class Shipment(Base):
    __tablename__ = "shipments"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), unique=True)
    origin: Mapped[str]
    expected_day: Mapped[int]


class Demand(Base):
    __tablename__ = "demand_history"
    __table_args__ = (CheckConstraint("units >= 0"),)

    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"), primary_key=True)
    day: Mapped[int] = mapped_column(primary_key=True)
    units: Mapped[int]
