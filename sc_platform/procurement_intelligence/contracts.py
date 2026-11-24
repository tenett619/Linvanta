from datetime import date
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator
from ..mrp.scenario_contracts import PlanningContext


class Rules(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    minimum_samples:int=Field(default=3,ge=2,le=30)
    reliable_samples:int=Field(default=10,ge=3,le=100)
    critical_otd:Decimal=Field(default=Decimal('.30'),ge=0,le=1)
    high_otd:Decimal=Field(default=Decimal('.60'),ge=0,le=1)
    medium_otd:Decimal=Field(default=Decimal('.90'),ge=0,le=1)
    long_lead_days:Decimal=Field(default=Decimal(21),gt=0,le=180)
    high_lead_cv:Decimal=Field(default=Decimal('.5'),gt=0)
    price_cv_warning:Decimal=Field(default=Decimal('.2'),gt=0)
    concentration_warning:Decimal=Field(default=Decimal('.4'),gt=0,le=1)
    weights:dict[str,Decimal]=Field(default_factory=lambda:dict(price=Decimal('.3'),delivery=Decimal('.3'),lead=Decimal('.2'),fulfillment=Decimal('.2')))

    @model_validator(mode='after')
    def valid(self):
        if not self.minimum_samples<=self.reliable_samples or not self.critical_otd<self.high_otd<self.medium_otd:
            raise ValueError('Evidence and risk thresholds must be increasing')
        if set(self.weights)!={'price','delivery','lead','fulfillment'} or any(v<0 for v in self.weights.values()) or sum(self.weights.values())!=1:
            raise ValueError('Four explicit score weights must be nonnegative and sum to one; no missing-weight redistribution')
        return self


class PreviewRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    context:PlanningContext
    rules:Rules=Field(default_factory=Rules)


class AllocationRequest(PreviewRequest):
    recommendation_id:str=Field(min_length=1,max_length=140)
    currency:str|None=Field(default=None,pattern=r'^[A-Z]{3}$')
    expected_mrp_calculation_id:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')


class Candidate(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False,str_strip_whitespace=True)
    supplier:str=Field(min_length=1)
    sku:str=Field(min_length=1)
    uom:Literal['Nos','Kg','Meter']
    currency:str=Field(pattern=r'^[A-Z]{3}$')
    price_basis:str=Field(min_length=1)
    relationship_evidence:str|None=None
    approved:bool|None=None
    active:bool|None=None
    price:Decimal|None=Field(default=None,ge=0)
    lead_days:Decimal|None=Field(default=None,ge=0)
    lead_samples:int=Field(default=0,ge=0)
    otd:Decimal|None=Field(default=None,ge=0,le=1)
    otd_samples:int=Field(default=0,ge=0)
    composite:Decimal|None=Field(default=None,ge=0,le=100)
    moq:Decimal|None=Field(default=None,gt=0)
    multiple:Decimal|None=Field(default=None,gt=0)
    capacity:Decimal|None=Field(default=None,ge=0)
    constraint_evidence:str|None=None

    @model_validator(mode='after')
    def precision(self):
        step=Decimal(1) if self.uom=='Nos' else Decimal('.001')
        if any(v is not None and v%step for v in [self.moq,self.multiple,self.capacity]):
            raise ValueError('Constraint quantities must respect native stock units')
        if any(v is not None for v in [self.moq,self.multiple,self.capacity]) and not self.constraint_evidence:
            raise ValueError('MOQ, multiple and capacity require source evidence')
        return self
