from sqlalchemy import select

from .models import Demand, Inventory, Product, PurchaseOrder, Shipment, Supplier


def load_snapshot(session):
    def rows(model):
        return session.scalars(select(model).order_by(*model.__table__.primary_key)).all()

    return {model.__tablename__: rows(model) for model in (
        Supplier, Product, Inventory, PurchaseOrder, Shipment, Demand,
    )}
