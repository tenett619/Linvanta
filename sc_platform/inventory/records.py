from decimal import Decimal

from pydantic import BaseModel


class Item(BaseModel):
    document_id: str
    sku: str
    product: str
    category_id: str
    category: str
    stock_uom: str
    safety_stock: Decimal | None
    disabled: bool


class Warehouse(BaseModel):
    document_id: str
    name: str
    company: str
    parent_id: str | None
    is_group: bool
    disabled: bool
    is_rejected: bool
    warehouse_type: str | None


class Balance(BaseModel):
    document_id: str
    sku: str
    warehouse_id: str
    stock_uom: str
    actual_qty: Decimal | None
    projected_qty: Decimal | None
    reserved_stock: Decimal | None
    reserved_qty: Decimal | None
    reserved_qty_for_production: Decimal | None
    reserved_qty_for_sub_contract: Decimal | None
    reserved_qty_for_production_plan: Decimal | None
    ordered_qty: Decimal | None
    indented_qty: Decimal | None
    planned_qty: Decimal | None
    valuation_rate: Decimal | None
    stock_value: Decimal | None


class ReorderPolicy(BaseModel):
    document_id: str
    sku: str
    warehouse_id: str
    warehouse_group_id: str | None
    reorder_point: Decimal | None
    reorder_qty: Decimal | None
    material_request_type: str | None


class InventorySnapshot(BaseModel):
    currency: str
    items: list[Item]
    warehouses: list[Warehouse]
    balances: list[Balance]
    policies: list[ReorderPolicy]
