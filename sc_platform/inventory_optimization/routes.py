import hashlib
import json

from fastapi import APIRouter, HTTPException

from .contracts import Request
from .engine import calculate
from .inputs import options, prepare

router=APIRouter(prefix="/api/inventory/optimization",tags=["Synthetic Inventory Optimization"])


@router.get("/options")
def optimization_options():
    try:
        return options()
    except (ValueError,KeyError,OSError) as error:
        raise HTTPException(503,"Manufacturing dataset is unavailable or invalid") from error


@router.post("/preview")
def optimization_preview(request: Request):
    try:
        observations,source,assumptions=prepare(request)
        result=calculate(request,observations)
        result.update(source=source,assumptions=assumptions,parameters=request.model_dump(mode="json"))
        payload=json.loads(json.dumps(result,default=str,sort_keys=True))
        payload["calculation_id"]=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        return payload
    except (ValueError,KeyError) as error:
        raise HTTPException(422,detail=str(error)) from error
    except OSError as error:
        raise HTTPException(503,detail="Manufacturing dataset or forecast residual artifact unavailable") from error
