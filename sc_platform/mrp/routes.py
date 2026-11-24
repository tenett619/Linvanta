import hashlib
import json

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from .contracts import Request
from .engine import calculate
from .inputs import options, prepare
from .integration import IntegratedRequest, integrated_preview
from .scenario_contracts import AnalysisRequest
from .scenarios import analyze

router = APIRouter(prefix="/api/mrp", tags=["Synthetic Manufacturing MRP"])


@router.post("/scenario-analysis")
def scenario_analysis(request: AnalysisRequest):
    try:
        return analyze(request)
    except (ValueError, KeyError, ValidationError) as error:
        raise HTTPException(422, detail=str(error)) from error
    except OSError as error:
        raise HTTPException(503, detail="Manufacturing scenario source or forecast artifact is unavailable") from error


@router.post("/integrated-preview")
def integrated(request: IntegratedRequest):
    try:
        return integrated_preview(request)
    except (ValueError, KeyError, ValidationError) as error:
        raise HTTPException(422, detail=str(error)) from error
    except OSError as error:
        raise HTTPException(503, detail="Manufacturing data or policy inputs are unavailable") from error


@router.get("/options")
def planning_options():
    try:
        return options()
    except (OSError, ValueError, KeyError) as error:
        raise HTTPException(503, "Manufacturing dataset unavailable or invalid") from error


@router.post("/preview")
def preview(request: Request):
    try:
        items, boms, lines, demands, supplies, firm, source, assumptions, warnings = prepare(request)
        result = calculate(request, items, boms, lines, demands, supplies, firm)
        result["warnings"] = sorted(set(result["warnings"] + warnings))
        result.update(source=source, assumptions=assumptions,
                      parameters=request.model_dump(mode="json"),
                      opening_inventory=[i.model_dump(mode="json") for i in items])
        # Decimal strings avoid losing quantity precision in JSON.
        encoded = json.loads(json.dumps(result, default=str, sort_keys=True))
        encoded["calculation_id"] = hashlib.sha256(json.dumps(encoded, sort_keys=True).encode()).hexdigest()
        return encoded
    except (ValueError, KeyError, ValidationError) as error:
        raise HTTPException(422, detail=str(error)) from error
    except OSError as error:
        raise HTTPException(503, detail="Manufacturing dataset or forecast artifact is unavailable") from error
