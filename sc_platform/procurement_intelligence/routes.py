from fastapi import APIRouter,HTTPException,Query
from datetime import date
from .contracts import PreviewRequest,AllocationRequest
from .service import preview,allocate
from .inputs import prepare
from .rfq import Comparison, compare, demo

router=APIRouter(prefix='/api/procurement',tags=['Historical manufacturing procurement intelligence'])


def invoke(function,request):
    try:return function(request)
    except (ValueError,KeyError) as error:raise HTTPException(422,detail=str(error)) from error
    except OSError as error:raise HTTPException(503,detail='Manufacturing procurement source or forecast artifact unavailable') from error


@router.post('/intelligence/preview')
def intelligence_preview(request:PreviewRequest):return invoke(preview,request)


@router.post('/allocation/preview')
def allocation(request:AllocationRequest):return invoke(allocate,request)


@router.get('/intelligence/{kind}')
def identities(kind:str,planning_date:date=Query(...)):
    if kind not in ['suppliers','materials']:raise HTTPException(404,detail='Unknown procurement identity resource')
    if planning_date.weekday()!=0:raise HTTPException(422,detail='Planning date must be a Monday')
    facts,source=invoke(lambda stamp:prepare(stamp),planning_date)
    return dict(source=source,items=[dict(id=r['id'],name=r['name']) for r in facts[kind]])


@router.get('/rfq/demo', tags=['Synthetic RFQ comparison'])
def rfq_demo():
    return demo()


@router.post('/rfq/compare', tags=['Synthetic RFQ comparison'])
def rfq_compare(request: Comparison):
    try:
        return compare(request)
    except ValueError as error:
        raise HTTPException(422, detail=str(error)) from error
