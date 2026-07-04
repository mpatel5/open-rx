from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import tempfile
import shutil
import os

from backend.pipeline.orchestrator import (
    execute_pipeline,
    PipelineInputError,
    NoMedicationsFound,
)

app = FastAPI(title = "OpenRX API")

app.add_middleware(
    CORSMiddleware,
    allow_origins = ["http://localhost:5173"],
    allow_credentials = True,
    allow_methods = ["*"],
    allow_headers = ["*"],
)


@app.get("/")

def root():
    return {"message": "OpenRx API is running"}

@app.post("/api/analyze")
async def analyze_medication_file (file: UploadFile = File(...)):
    suffix = os.path.splitext(file.filename or "")[-1]

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name

        result = execute_pipeline(file_path=tmp_path)

        return {
            "ok": True,
            "summary": build_frontend_summary(result),
            "result": result,
        }

    except PipelineInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    except NoMedicationsFound:
        raise HTTPException(status_code=422, detail="No medications found in the uploaded file.")

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    
    finally:
        try:
            if "tmp_path" in locals():
                os.remove(tmp_path)
        except Exception:
            pass


def build_frontend_summary(result: dict) -> dict:
    patient = result.get("patient", {})
    meds = result.get("medications", [])

    executive = result.get("executive_summary", {})
    action_dashboard = result.get("action_dashboard", {})
    recommendation_registry = result.get("recommendation_registry", {})

    labs = patient.get("labs", {})

    score_tiers = executive.get("score_tiers", [])

    def get_score_tier(key: str):
        for item in score_tiers:
            if item.get("key") == key:
                return item.get("score")
        return None

    return {
        "patient": {
            "name": patient.get("name"),
            "age": patient.get("age"),
            "sex": patient.get("sex"),
            "conditions": patient.get("conditions", []),
            "labs": {
                "egfr": labs.get("egfr"),
                "creatinine": labs.get("creatinine"),
                "potassium": labs.get("potassium"),
                "inr": labs.get("inr"),
            },
        },
        "medication_count": len(meds),
        "medications": [
            {
                "raw_name": m.get("raw_name"),
                "generic_name": m.get("generic_name"),
                "status": m.get("status"),
            }
            for m in meds
        ],
        "mos": {
            "current": executive.get("optimization_score"),
            "current_display": executive.get("optimization_score_display"),
            "recommended": get_score_tier("recommended_regimen"),
            "projected": get_score_tier("projected_achievable"),
            "risk_level": executive.get("overall_risk_label")
            or executive.get("overall_risk"),
            "category": executive.get("score_category"),
        },
        "actions": extract_actions(recommendation_registry, action_dashboard),
    }

def extract_actions(recommendation_registry: dict, action_dashboard: dict) -> list[dict]:
    actions = []

    recommendations = recommendation_registry.get("recommendations", [])

    if isinstance(recommendations, list):
        for item in recommendations:
            action = item.get("action") or {}
            confidence = item.get("confidence") or {}

            actions.append({
                "id": item.get("id"),
                "priority": item.get("priority"),
                "urgency": item.get("urgency"),
                "action": action.get("display") or item.get("title"),
                "reason": item.get("reason"),
                "expected_benefit": item.get("expected_benefit"),
                "risk_if_ignored": item.get("risk_if_ignored"),
                "confidence": confidence.get("percent"),
                "status": item.get("status"),
                "assigned": item.get("assigned_to") or item.get("assigned"),
                "due": item.get("due_date") or item.get("due"),
            })

    return actions