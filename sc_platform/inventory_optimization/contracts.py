from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..mrp.contracts import Item, Supply


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    planning_date: date = date(2026, 11, 9)
    cohort: Literal["raw_consumption", "finished_demand"] = "raw_consumption"
    selected_skus: list[str] = Field(default_factory=list, max_length=40)
    service_level: Decimal = Decimal(".95")
    review_weeks: int = Field(default=1, ge=1, le=8)
    lookback_weeks: int = Field(default=52, ge=8, le=104)
    demand_variability: Literal["historical", "forecast_error"] = "historical"
    lead_variability: Literal["auto", "demand_only", "combined"] = "auto"
    forecast_model: Literal["Moving Average", "ETS", "XGBoost pooled", "XGBoost individual",
                            "Last observation"] = "XGBoost pooled"
    abc_a: Decimal = Field(default=Decimal(".80"), gt=0, lt=1)
    abc_b: Decimal = Field(default=Decimal(".95"), gt=0, lt=1)
    xyz_x: Decimal = Field(default=Decimal(".50"), gt=0, le=10)
    xyz_y: Decimal = Field(default=Decimal("1"), gt=0, le=20)
    excess_multiplier: Decimal = Field(default=Decimal("1.5"), ge=1, le=10)
    allocated_stock: dict[str, Decimal] = Field(default_factory=dict, max_length=40)
    lead_time_override_days: dict[str, Decimal] = Field(default_factory=dict, max_length=40)

    @model_validator(mode="after")
    def validate_policy(self):
        if self.planning_date.weekday() != 0:
            raise ValueError("Planning date must be a Monday")
        if self.service_level not in {Decimal(".90"), Decimal(".95"), Decimal(".975"), Decimal(".99")}:
            raise ValueError("Service level must be 90%, 95%, 97.5% or 99%")
        if self.abc_a >= self.abc_b or self.xyz_x >= self.xyz_y:
            raise ValueError("Classification thresholds must be increasing")
        if len(set(self.selected_skus)) != len(self.selected_skus):
            raise ValueError("Duplicate selected SKU")
        for value in [*self.allocated_stock.values(), *self.lead_time_override_days.values()]:
            if not value.is_finite() or value < 0:
                raise ValueError("Scenario quantities must be finite and nonnegative")
        if any(x > 180 for x in self.lead_time_override_days.values()):
            raise ValueError("Lead scenario must be at most 180 days")
        return self


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    item: Item
    name: str
    demand: list[Decimal] = Field(max_length=104)
    demand_dates: list[date] = Field(max_length=104)
    lead_days: list[Decimal] = Field(default_factory=list, max_length=300)
    quoted_lead_days: Decimal | None = Field(default=None, ge=0, le=180)
    unit_cost: Decimal | None = Field(default=None, ge=0)
    cost_basis: str = "Synthetic opening valuation reference"
    forecast_errors: list[Decimal] = Field(default_factory=list, max_length=104)
    supplies: list[Supply] = Field(default_factory=list, max_length=1000)
    moq: Decimal | None = Field(default=None, gt=0)
    order_multiple: Decimal | None = Field(default=None, gt=0)
    constraint_source: str | None = None

    @model_validator(mode="after")
    def consistent(self):
        if len(self.demand) != len(self.demand_dates) or len(set(self.demand_dates)) != len(self.demand_dates):
            raise ValueError("Demand dates and values must be unique and aligned")
        if self.demand_dates != sorted(self.demand_dates):
            raise ValueError("Demand observations must be chronological")
        if any(x < 0 or not x.is_finite() for x in [*self.demand, *self.lead_days]):
            raise ValueError("Demand and lead-time observations must be finite and nonnegative")
        if any(s.sku != self.item.sku for s in self.supplies):
            raise ValueError("Supply SKU does not match inventory")
        if len({s.id for s in self.supplies}) != len(self.supplies):
            raise ValueError("Duplicate incoming supply")
        step = Decimal(1) if self.item.uom == "Nos" else Decimal(".001")
        if any((s.ordered - s.received - s.cancelled) % step for s in self.supplies):
            raise ValueError("Incoming supply does not match stock UOM precision")
        if (self.moq or self.order_multiple) and not self.constraint_source:
            raise ValueError("Purchasing constraints need a documented source")
        if any(x is not None and x % step for x in [self.moq, self.order_multiple]):
            raise ValueError("Purchasing constraint does not match stock UOM precision")
        return self
