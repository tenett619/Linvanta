from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    start_date: date = date(2026, 5, 18)
    horizon_weeks: Literal[1, 4] = 4
    bucket_days: Literal[7] = 7
    finished_products: list[str] = Field(default_factory=list, max_length=10)
    demand_policy: Literal["consume_forecast", "orders_only"] = "consume_forecast"
    forecast_model: Literal["Moving Average", "ETS", "XGBoost pooled", "XGBoost individual",
                            "Last observation"] = "XGBoost pooled"
    production_lead_days: int = Field(default=0, ge=0, le=28)
    reschedule_overdue_work: bool = False
    safety_stock: dict[str, Decimal] = Field(default_factory=dict, max_length=40)
    allocated_stock: dict[str, Decimal] = Field(default_factory=dict, max_length=40)

    @model_validator(mode="after")
    def valid(self):
        if self.start_date.weekday() != 0:
            raise ValueError("Planning start must be a Monday")
        if len(self.finished_products) != len(set(self.finished_products)):
            raise ValueError("Duplicate finished products")
        if any(not x.is_finite() or x < 0 for x in
               [*self.safety_stock.values(), *self.allocated_stock.values()]):
            raise ValueError("Stock assumptions must be finite and nonnegative")
        return self


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    sku: str
    uom: Literal["Nos", "Kg", "Meter"]
    warehouse: str
    kind: Literal["finished", "raw"]
    on_hand: Decimal = Field(ge=0)
    allocated: Decimal = Field(default=Decimal(0), ge=0)
    safety_stock: Decimal = Field(default=Decimal(0), ge=0)
    supplier: str | None = None
    lead_days: int = Field(default=0, ge=0)
    lead_samples: int = Field(default=0, ge=0)
    lead_basis: str = "Explicit input"

    @model_validator(mode="after")
    def valid(self):
        if self.allocated > self.on_hand:
            raise ValueError("Allocated stock exceeds physical on-hand")
        step = Decimal(1) if self.uom == "Nos" else Decimal(".001")
        if any(v % step for v in (self.on_hand, self.allocated, self.safety_stock)):
            raise ValueError("Stock quantity does not match stock UOM precision")
        return self


class Demand(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    sku: str
    week: date
    forecast: Decimal = Field(default=Decimal(0), ge=0)
    confirmed: Decimal = Field(default=Decimal(0), ge=0)
    delivered: Decimal = Field(default=Decimal(0), ge=0)
    cancelled: Decimal = Field(default=Decimal(0), ge=0)
    backlog: Decimal = Field(default=Decimal(0), ge=0)

    @model_validator(mode="after")
    def valid(self):
        if self.delivered + self.cancelled > self.confirmed:
            raise ValueError("Delivered/cancelled demand exceeds confirmed orders")
        return self


class Supply(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str
    sku: str
    due: date
    ordered: Decimal = Field(gt=0)
    received: Decimal = Field(default=Decimal(0), ge=0)
    cancelled: Decimal = Field(default=Decimal(0), ge=0)

    @model_validator(mode="after")
    def valid(self):
        if self.received + self.cancelled > self.ordered:
            raise ValueError("Received/cancelled supply exceeds ordered quantity")
        return self
