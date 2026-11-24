"""Explicit dated, bounded, calculation-only scenario contracts."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from .contracts import Request


class PlanningContext(Request):
    start_date: date  # No historical default may silently become an operational date.
    as_of_date: date | None = None
    mode: Literal['historical', 'operational'] = 'historical'
    lookback_weeks: int = Field(default=52, ge=8, le=104)
    service_level: Decimal = Decimal('.95')
    demand_variability: Literal['historical', 'forecast_error'] = 'historical'
    lead_variability: Literal['auto', 'demand_only', 'combined'] = 'auto'
    approaching_release_days: int = Field(default=7, ge=0, le=14)

    @model_validator(mode='after')
    def shared_context(self):
        expected = self.start_date - timedelta(days=1)
        if self.as_of_date is not None and self.as_of_date != expected:
            raise ValueError('As-of must be the Sunday immediately before planning Monday')
        self.as_of_date = expected
        if self.service_level not in {Decimal('.90'), Decimal('.95'), Decimal('.975'), Decimal('.99')}:
            raise ValueError('Scenario service level must be 90%, 95%, 97.5% or 99%')
        self.service_level = self.service_level.normalize()
        if any(self.safety_stock.values()):
            raise ValueError('Scenario safety-stock floors must come from Inventory Optimization')
        return self


class Scenario(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=64)
    service_level: Decimal = Decimal('.95')
    demand_multiplier: Decimal = Decimal(1)
    delay_days: Literal[0, 3, 7, 14] = 0
    suppliers: list[str] = Field(default_factory=list, max_length=5)
    components: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode='after')
    def bounded(self):
        if self.service_level not in {Decimal('.90'), Decimal('.95'), Decimal('.975'), Decimal('.99')}:
            raise ValueError('Scenario service level must be 90%, 95%, 97.5% or 99%')
        if self.demand_multiplier not in {Decimal('.90'), Decimal(1), Decimal('1.10'), Decimal('1.20')}:
            raise ValueError('Demand stress must be -10%, base, +10% or +20%')
        if len(set(self.suppliers)) != len(self.suppliers) or len(set(self.components)) != len(self.components):
            raise ValueError('Duplicate supplier or component selection')
        self.service_level = self.service_level.normalize()
        self.demand_multiplier = self.demand_multiplier.normalize()
        return self


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    context: PlanningContext
    scenarios: list[Scenario] = Field(min_length=1, max_length=8)

    @model_validator(mode='after')
    def unique_names(self):
        if len({s.name for s in self.scenarios}) != len(self.scenarios):
            raise ValueError('Scenario names must be unique')
        return self
