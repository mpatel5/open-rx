import json
import logging
import os
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

load_dotenv(override=False)

from backend.pipeline.orchestrator import (  # noqa: E402
    NoMedicationsFound,
    PipelineInputError,
    execute_pipeline,
)
from backend.pipeline.workflow import _wrap_medication_entries, process_input  # noqa: E402
from backend.services.documentation.note_context import build_note_context  # noqa: E402
from backend.services.documentation.renderers import NOTE_RENDERERS  # noqa: E402
from backend.services.identity.clinician_auth import (  # noqa: E402
    AuthError,
    get_verified_clinician,
    get_dev_auth_info,
    init_clinician_auth_db,
    list_verified_clinicians,
    login as clinician_login,
    logout as clinician_logout,
    register_clinician,
    request_password_reset,
    reset_password,
    validate_session,
    verify_email,
)
from backend.services.identity.patient_auth import (  # noqa: E402
    AuthError as PatientAuthError,
    dev_oauth_login,
    email_login as patient_email_login,
    init_patient_auth_db,
    logout as patient_logout,
    oauth_config as patient_oauth_config,
    oauth_login as patient_oauth_login,
    resolve_patient_account,
    resolve_patient_id,
    register as register_patient,
    validate_session as validate_patient_session,
)
from backend.services.patient.saved_reviews import (  # noqa: E402
    delete_saved_review as delete_patient_saved_review,
    get_saved_review as get_patient_saved_review,
    init_patient_saved_reviews_db,
    list_saved_reviews as list_patient_saved_reviews,
    upsert_saved_review as upsert_patient_saved_review,
)
from backend.services.clinical.patient_handoff import (  # noqa: E402
    HandoffError,
    complete_submission,
    create_submission_message,
    decide_submission,
    get_clinician_submission,
    get_completion_pdf,
    init_patient_handoff_db,
    list_clinician_inbox,
    list_patient_submissions,
    list_submission_messages,
    mark_submission_viewed,
    dismiss_clinician_submission,
    dismiss_submissions_for_clinician_patient,
    submit_review as submit_patient_review,
)
from backend.services.identity.platform_auth import (  # noqa: E402
    PlatformAuthError,
    dev_oauth_login as platform_dev_oauth_login,
    get_dev_auth_info as platform_dev_auth_info,
    init_platform_auth_db,
    login as platform_login,
    logout as platform_logout,
    oauth_config as platform_oauth_config,
    oauth_login as platform_oauth_login,
    request_password_reset as platform_request_password_reset,
    reset_password as platform_reset_password,
    validate_session as validate_platform_session,
    verify_email as platform_verify_email,
)
from backend.services.identity.platform_csrf import (  # noqa: E402
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    csrf_cookie_flags,
    new_csrf_token,
    validate_csrf,
)
from backend.services.identity.platform_rate_limit import RateLimitError  # noqa: E402
from backend.services.identity.platform_rbac import (  # noqa: E402
    PERM_KM_ACTIVATE,
    PERM_KM_PROMOTE,
    PERM_KM_REVIEW,
    PERM_KM_VIEW,
    has_permission,
    primary_workspace_route,
)
from backend.services.identity.platform_sessions import (  # noqa: E402
    clear_session_cookie,
    read_csrf_token,
    read_session_token,
    session_cookie_secure,
    set_session_cookie,
)
from backend.services.identity.nppes import lookup_npi  # noqa: E402
from backend.services.llm import (  # noqa: E402
    answer_question,
    extract_case_from_text,
    generate_action_explanations,
    iter_answer_question,
    iter_polish_note,
    llm_available,
    polish_note,
)

logger = logging.getLogger("openrx.api")

app = FastAPI(title="OpenRx API")


from backend.screening_routes import router as screening_router  # noqa: E402

app.include_router(screening_router)


@app.on_event("startup")
def _init_auth_databases():
    from backend.services.knowledge.production_ops import bootstrap_production_operations
    from backend.services.knowledge.sources.screening.session_store import init_screening_session_db
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.store import (
        init_opioid_trajectory_db,
    )

    init_clinician_auth_db()
    init_patient_auth_db()
    init_patient_saved_reviews_db()
    init_patient_handoff_db()
    init_platform_auth_db()
    init_screening_session_db()
    init_opioid_trajectory_db()
    from backend.services.clinical.clinician_registry import init_clinician_registry_db

    init_clinician_registry_db()
    bootstrap_production_operations()


# Extra allowed origins for production (comma-separated).
# Single-host Render (UI+API same origin) needs none; dual-host still lists the UI URL:
#   OPENRX_CORS_ORIGINS=https://openrx.vercel.app
_extra_origins = [
    o.strip()
    for o in os.environ.get("OPENRX_CORS_ORIGINS", "").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        *_extra_origins,
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_REPO_ROOT = Path(__file__).resolve().parents[1]

DEMO_CASES = {
    "polypharmacy": {
        "id": "polypharmacy",
        "label": "Mary Smith, 78",
        "description": "Polypharmacy: 11 medications, anticoagulant + NSAID, duplicate statin.",
        "file": _REPO_ROOT / "examples" / "demo_inputs" / "test_polypharmacy.txt",
    },
    "data_quality": {
        "id": "data_quality",
        "label": "Angela Torres, 68",
        "description": "Data-quality stress: conflicting eGFR, duplicate metformin, missing labs.",
        "file": _REPO_ROOT / "examples" / "demo_inputs" / "test_data_quality_stress.txt",
    },
}


@app.get("/api/health")
def api_health():
    """JSON health for Render / load balancers (works even when ``/`` serves the SPA)."""
    return {"message": "OpenRx API is running", "llm_available": llm_available()}


@app.get("/")
def root():
    from backend.spa import frontend_index_path

    index = frontend_index_path()
    if index is not None:
        return FileResponse(index)
    return {"message": "OpenRx API is running", "llm_available": llm_available()}


def _analysis_debug_enabled() -> bool:
    """True when local/dev should surface exception class/message to the client."""
    if os.environ.get("OPENRX_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"}:
        return True
    env = os.environ.get("ENV", os.environ.get("ENVIRONMENT", "")).strip().lower()
    return env in {"development", "dev", "local"}


def _run_analysis(*, file_path: str | None = None, input_result: dict | None = None) -> dict:
    """Shared analyze wrapper: pipeline → summary → precomputed explanations."""
    error_id = uuid.uuid4().hex[:12]
    try:
        result = execute_pipeline(file_path=file_path, input_result=input_result)

        summary = build_frontend_summary(result)

        # Precompute plain-language explanations alongside the deterministic run so
        # both role views render instantly; fall back to engine reasons when the
        # LLM is unavailable.
        explanations = generate_action_explanations(summary.get("actions") or [])
        for action in summary.get("actions") or []:
            if isinstance(action, dict):
                action["plain_language"] = explanations.get(action.get("id"))

        return {
            "ok": True,
            "llm_available": llm_available(),
            "summary": summary,
            "result": result,
        }
    except PipelineInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except NoMedicationsFound:
        raise HTTPException(status_code=422, detail="No medications found in the input.")
    except HTTPException:
        raise
    except Exception as exc:
        # Always keep the full traceback + correlation id in server logs.
        logger.exception("Pipeline failed error_id=%s", error_id)
        if _analysis_debug_enabled():
            detail = (
                "Analysis failed unexpectedly. "
                f"[error_id={error_id}] {type(exc).__name__}: {exc}"
            )
        else:
            # Production stays user-safe; error_id lets support match server logs.
            detail = (
                "Analysis failed unexpectedly. Please try again or contact support. "
                f"(error_id: {error_id})"
            )
        raise HTTPException(status_code=500, detail=detail) from exc


# Plain `def` (not async) so FastAPI runs the multi-second pipeline in its
# threadpool instead of blocking the event loop.
@app.post("/api/analyze")
def analyze_medication_file(file: UploadFile = File(...)):
    suffix = os.path.splitext(file.filename or "")[-1]
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name
        return _run_analysis(file_path=tmp_path)
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


@app.post("/api/extract/medications-file")
def extract_medications_file(file: UploadFile = File(...)):
    """Quickly extract intake data without running the full clinical pipeline."""
    suffix = os.path.splitext(file.filename or "")[-1]
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name
        result = process_input(tmp_path)
        if not result.get("medications"):
            raise HTTPException(
                status_code=422,
                detail="No medication names could be read from the uploaded file.",
            )
        return {"ok": True, "result": result}
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.exception("Medication file extraction failed")
        raise HTTPException(
            status_code=500,
            detail="The medication file could not be read. Please try a clearer image or PDF.",
        )
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


class ManualIntake(BaseModel):
    """Structured intake from the manual-entry form (either role)."""

    medications: list[str | dict] = Field(min_length=1)
    name: str | None = None
    age: float | None = None
    sex: str | None = None
    pregnant: bool | None = None
    breastfeeding: bool | None = None
    menopausal: bool | None = None
    conditions: list[str] = []
    # Display strings and/or structured allergy records (chip / RxNorm / free-text).
    allergies: list[str | dict] = []
    allergies_reviewed: bool = False
    labs: dict[str, float] = {}
    weight_kg: float | None = None


class CaseExtractRequest(BaseModel):
    text: str = Field(min_length=1, max_length=12000)


@app.post("/api/extract/case")
def extract_case(request: CaseExtractRequest):
    """NL → structured intake for confirmation chips (does not run the engine)."""
    extracted = extract_case_from_text(request.text)
    return {"extracted": extracted, "llm_available": llm_available()}


class RxNormDisambiguateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    max_candidates: int = Field(default=5, ge=1, le=10)


@app.post("/api/rxnorm/disambiguate")
def disambiguate_rxnorm(request: RxNormDisambiguateRequest):
    """Ranked RxNorm candidates for patient medication confirmation."""
    from backend.services.normalization.rxnorm import disambiguate_medication

    return disambiguate_medication(request.name, max_candidates=request.max_candidates)


class AllergyOptionsRequest(BaseModel):
    medications: list[str] = Field(default_factory=list)


@app.post("/api/intake/allergy-options")
def intake_allergy_options(request: AllergyOptionsRequest):
    """
    One regimen-level allergy questionnaire built from DailyMed labels only.

    Intake UX only — clinical allergy findings still scan DailyMed separately.
    RxNorm is not used to decide which chips appear.
    """
    from backend.services.adaptive.allergy_intake import resolve_allergy_options

    meds = [m.strip() for m in (request.medications or []) if str(m).strip()]
    return resolve_allergy_options(meds)


@app.get("/api/rxnorm/allergy-autocomplete")
def allergy_autocomplete(q: str = "", limit: int = 8):
    """
    RxNorm autocomplete for the Other allergy path only.

    Prefers ingredient and brand concepts; collapses dose/strength forms.
    """
    from backend.services.adaptive.allergy_intake import suggest_allergy_allergens

    capped = max(1, min(int(limit or 8), 20))
    return suggest_allergy_allergens(q, limit=capped)

@app.get("/api/medications/autocomplete")
def medications_autocomplete(q: str = "", limit: int = 600):
    """DailyMed medication typeahead — local SPL bulk DB, live API backup."""
    from backend.spl_bulk_db import autocomplete_medication_names

    query = (q or "").strip()
    if len(query) < 1:
        return {"query": query, "suggestions": [], "source": None}
    suggestions = autocomplete_medication_names(query, limit=limit)
    source = None
    if suggestions:
        # Homogeneous per response: local index (dailymed_spl) or live API backup.
        source = suggestions[0].get("source") or None
    return {
        "query": query,
        "suggestions": suggestions,
        "source": source,
    }


@app.get("/api/costplus/options")
def costplus_options(
    q: str = "",
    strength: str | None = None,
    form: str | None = None,
):
    """Available Cost Plus strengths / forms / packs for a medication name."""
    from backend.services.optimization.cost import list_costplus_options
    from backend.services.optimization.costplus_loader import ensure_costplus_products

    query = (q or "").strip()
    if len(query) < 1:
        return {"query": query, "forms": [], "strengths": [], "packs": []}
    ensure_costplus_products()
    return list_costplus_options(query, strength=strength, form=form)


def _medication_names(raw: list) -> list[str]:
    names: list[str] = []
    for item in raw or []:
        if isinstance(item, dict):
            name = str(
                item.get("name")
                or item.get("medication")
                or item.get("generic_name")
                or ""
            ).strip()
        else:
            name = str(item or "").strip()
        if name:
            names.append(name)
    return names


class AdaptiveIntakeRequest(BaseModel):
    """Patient interview snapshot for the adaptive trigger engine."""

    medications: list[str | dict] = Field(min_length=1)
    age: float | None = None
    sex: str | None = None
    pregnant: bool | None = None
    breastfeeding: bool | None = None
    menopausal: bool | None = None
    allergies: list[str | dict] = []
    labs: dict[str, float] = {}
    weight_kg: float | None = None
    conditions: list[str] = []
    answered_question_ids: list[str] = []
    med_follow_ups: dict[str, dict] = {}


@app.post("/api/intake/adaptive")
def adaptive_intake_evaluate(request: AdaptiveIntakeRequest):
    """
    DailyMed + patient-context risk assessment for adaptive interview branches.

    Returns lab panel suggestions and follow-up questions generated from
    structured labeling signals — not hardcoded medication questionnaires.
    """
    from backend.services.adaptive import evaluate_adaptive_intake

    allergy_items = []
    for item in request.allergies or []:
        if isinstance(item, dict):
            allergy_items.append(item)
        else:
            text = str(item or "").strip()
            if text:
                allergy_items.append(text)

    return evaluate_adaptive_intake(
        medications=_medication_names(request.medications),
        age=request.age,
        sex=(request.sex or "").strip().lower() or None,
        pregnant=request.pregnant,
        breastfeeding=request.breastfeeding,
        menopausal=request.menopausal,
        allergies=allergy_items,
        labs={k: v for k, v in request.labs.items() if v is not None},
        weight_kg=request.weight_kg,
        conditions=[c.strip() for c in request.conditions if c.strip()],
        answered_question_ids=list(request.answered_question_ids or []),
        med_follow_ups=request.med_follow_ups or {},
    )


class NpiLookupRequest(BaseModel):
    npi: str = Field(min_length=10, max_length=20)


@app.post("/api/npi/verify")
def verify_npi(request: NpiLookupRequest):
    """Public NPPES registry lookup — gates the provider session."""
    result = lookup_npi(request.npi)
    if not result.get("verified"):
        raise HTTPException(status_code=404, detail=result.get("error") or "NPI not found.")
    return result


def _auth_error(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


def _patient_auth_error(exc: PatientAuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


def _platform_auth_error(exc: PlatformAuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


def _rate_limit_error(exc: RateLimitError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


def _set_csrf_cookie(response: Response, token: str | None = None) -> str:
    value = token or new_csrf_token()
    response.set_cookie(CSRF_COOKIE_NAME, value, **csrf_cookie_flags(secure=session_cookie_secure()))
    return value


def _require_csrf(request: Request) -> None:
    if not validate_csrf(
        cookie_value=read_csrf_token(request),
        header_value=request.headers.get(CSRF_HEADER_NAME),
    ):
        raise HTTPException(status_code=403, detail="CSRF validation failed.")


def _current_platform_user(request: Request) -> dict | None:
    return validate_platform_session(read_session_token(request))


def _require_platform_user(request: Request) -> dict[str, Any]:
    user = _current_platform_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not signed in.")
    return user


def _require_permission(request: Request, permission: str) -> dict[str, Any]:
    user = _require_platform_user(request)
    if not has_permission(user.get("roles", []), permission):
        raise HTTPException(status_code=403, detail="Access denied.")
    return user


def _attach_platform_session(response: Response, session_token: str) -> str:
    set_session_cookie(response, session_token)
    return _set_csrf_cookie(response)


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


class ClinicianRegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=256)
    npi: str = Field(min_length=10, max_length=20)


class ClinicianLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class ClinicianForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    npi: str = Field(min_length=10, max_length=20)


class ClinicianResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    password: str = Field(min_length=8, max_length=256)


class PatientOAuthRequest(BaseModel):
    provider: str = Field(min_length=3, max_length=16)
    id_token: str = Field(min_length=10, max_length=8192)
    name: str | None = Field(default=None, max_length=120)


class PatientDevOAuthRequest(BaseModel):
    provider: str = Field(min_length=3, max_length=16)


class PatientRegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=256)
    name: str | None = Field(default=None, max_length=120)


class PatientLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class PatientSavedReviewRequest(BaseModel):
    entry: dict


class PatientReviewSubmissionRequest(BaseModel):
    clinician_id: int
    consent: bool


class ClinicianSubmissionDecisionRequest(BaseModel):
    action: str = Field(min_length=6, max_length=7)
    note: str | None = Field(default=None, max_length=500)


class SubmissionMessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class ClinicianSubmissionCompleteRequest(BaseModel):
    note: str = Field(min_length=1, max_length=10000)


@app.get("/api/patient/auth/oauth-config")
def patient_auth_oauth_config():
    """Public OAuth client configuration for patient sign-in."""
    return {"ok": True, **patient_oauth_config()}


@app.post("/api/patient/auth/oauth")
def patient_auth_oauth(request: PatientOAuthRequest):
    """Sign in with a verified Google or Apple identity token."""
    try:
        return patient_oauth_login(
            provider=request.provider,
            id_token=request.id_token,
            name=request.name,
        )
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)


@app.post("/api/patient/auth/oauth/dev")
def patient_auth_oauth_dev(request: PatientDevOAuthRequest):
    """Local dev sign-in when OAuth client IDs are not configured."""
    try:
        return dev_oauth_login(provider=request.provider)
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)


@app.post("/api/patient/auth/register")
def patient_auth_register(request: PatientRegisterRequest):
    """Create an email/password patient account and issue a session."""
    try:
        return register_patient(
            email=request.email,
            password=request.password,
            name=request.name,
        )
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)


@app.post("/api/patient/auth/login")
def patient_auth_login(request: PatientLoginRequest):
    """Sign in an email/password patient account."""
    try:
        return patient_email_login(email=request.email, password=request.password)
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)


@app.get("/api/patient/auth/me")
def patient_auth_me(authorization: str | None = Header(default=None)):
    patient = validate_patient_session(_bearer_token(authorization))
    if not patient:
        raise HTTPException(status_code=401, detail="Not signed in.")
    return {"ok": True, "patient": patient}


@app.post("/api/patient/auth/logout")
def patient_auth_logout(authorization: str | None = Header(default=None)):
    return patient_logout(_bearer_token(authorization))


@app.get("/api/patient/reviews")
def patient_list_saved_reviews(authorization: str | None = Header(default=None)):
    """List saved medication reviews and Q&A sessions for the signed-in patient."""
    try:
        reviews = list_patient_saved_reviews(_bearer_token(authorization))
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    return {"ok": True, "reviews": reviews}


@app.put("/api/patient/reviews/{review_id}")
def patient_upsert_saved_review(
    review_id: str,
    request: PatientSavedReviewRequest,
    authorization: str | None = Header(default=None),
):
    """Create or update a saved review for the signed-in patient."""
    entry = dict(request.entry or {})
    entry["id"] = review_id
    try:
        reviews = upsert_patient_saved_review(_bearer_token(authorization), entry)
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    return {"ok": True, "reviews": reviews}


@app.delete("/api/patient/reviews/{review_id}")
def patient_delete_saved_review(
    review_id: str,
    authorization: str | None = Header(default=None),
):
    """Delete a saved review for the signed-in patient."""
    try:
        reviews = delete_patient_saved_review(_bearer_token(authorization), review_id)
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    return {"ok": True, "reviews": reviews}


def _handle_handoff_error(exc: HandoffError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/api/patient/clinicians")
def patient_clinician_directory(
    q: str = Query(default="", max_length=120),
    authorization: str | None = Header(default=None),
):
    """Verified clinician directory fields safe for patient selection."""
    try:
        resolve_patient_id(_bearer_token(authorization))
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    return {"ok": True, "clinicians": list_verified_clinicians(query=q)}


@app.post("/api/patient/reviews/{review_id}/submissions")
def patient_submit_review_to_clinician(
    review_id: str,
    request: PatientReviewSubmissionRequest,
    authorization: str | None = Header(default=None),
):
    token = _bearer_token(authorization)
    try:
        patient = resolve_patient_account(token)
        review = get_patient_saved_review(token, review_id)
        clinician = get_verified_clinician(request.clinician_id)
        submission = submit_patient_review(
            patient_id=patient["id"],
            patient_name=patient["name"],
            patient_email=patient.get("email"),
            saved_review=review,
            clinician=clinician,
            consented=request.consent,
        )
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "submission": submission}


@app.get("/api/patient/submissions")
def patient_submission_updates(authorization: str | None = Header(default=None)):
    try:
        patient_id = resolve_patient_id(_bearer_token(authorization))
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    return {"ok": True, "submissions": list_patient_submissions(patient_id)}


@app.get("/api/patient/reviews/{review_id}/submissions")
def patient_review_submission_status(
    review_id: str,
    authorization: str | None = Header(default=None),
):
    try:
        patient_id = resolve_patient_id(_bearer_token(authorization))
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    return {
        "ok": True,
        "submissions": list_patient_submissions(patient_id, review_id),
    }


@app.get("/api/patient/submissions/{submission_id}/messages")
def patient_submission_messages(
    submission_id: str,
    authorization: str | None = Header(default=None),
):
    try:
        patient_id = resolve_patient_id(_bearer_token(authorization))
        messages = list_submission_messages(submission_id, patient_id=patient_id)
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "messages": messages}


@app.post("/api/patient/submissions/{submission_id}/messages")
def patient_send_submission_message(
    submission_id: str,
    request: SubmissionMessageRequest,
    authorization: str | None = Header(default=None),
):
    try:
        patient_id = resolve_patient_id(_bearer_token(authorization))
        message = create_submission_message(
            submission_id,
            sender_role="patient",
            sender_id=patient_id,
            body=request.body,
        )
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "message": message}


@app.get("/api/clinician/auth/dev-info")
def clinician_dev_info():
    """Expose local dev login credentials when auth email delivery is disabled."""
    info = get_dev_auth_info()
    if not info:
        raise HTTPException(status_code=404, detail="Not available.")
    return {"ok": True, **info}


@app.post("/api/clinician/auth/register")
def clinician_register(request: ClinicianRegisterRequest):
    """Register a clinician account; remains inactive until email is verified."""
    try:
        return register_clinician(email=request.email, password=request.password, npi=request.npi)
    except AuthError as exc:
        raise _auth_error(exc)


@app.get("/api/clinician/auth/verify-email")
def clinician_verify_email(token: str):
    """Activate a clinician account after the user clicks the verification link."""
    try:
        return verify_email(token)
    except AuthError as exc:
        raise _auth_error(exc)


@app.post("/api/clinician/auth/login")
def clinician_auth_login(request: ClinicianLoginRequest):
    """Sign in with email and password after the account email is verified."""
    try:
        return clinician_login(email=request.email, password=request.password)
    except AuthError as exc:
        raise _auth_error(exc)


@app.get("/api/clinician/auth/me")
def clinician_auth_me(authorization: str | None = Header(default=None)):
    """Return the signed-in clinician profile for a bearer session token."""
    provider = validate_session(_bearer_token(authorization))
    if not provider:
        raise HTTPException(status_code=401, detail="Invalid or expired session.")
    return {"ok": True, "provider": provider}


@app.post("/api/clinician/auth/logout")
def clinician_auth_logout(authorization: str | None = Header(default=None)):
    return clinician_logout(_bearer_token(authorization))


@app.post("/api/clinician/auth/forgot-password")
def clinician_forgot_password(request: ClinicianForgotPasswordRequest):
    """Send a password reset link when email and NPI match a verified account."""
    try:
        return request_password_reset(email=request.email, npi=request.npi)
    except AuthError as exc:
        raise _auth_error(exc)


@app.post("/api/clinician/auth/reset-password")
def clinician_reset_password(request: ClinicianResetPasswordRequest):
    """Set a new password using a one-time reset token."""
    try:
        return reset_password(token=request.token, password=request.password)
    except AuthError as exc:
        raise _auth_error(exc)


class PlatformOAuthRequest(BaseModel):
    provider: str = Field(min_length=3, max_length=16)
    id_token: str = Field(min_length=10, max_length=8192)
    name: str | None = Field(default=None, max_length=120)


class PlatformDevOAuthRequest(BaseModel):
    provider: str = Field(min_length=3, max_length=16)


class PlatformLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class PlatformForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class PlatformResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    password: str = Field(min_length=8, max_length=256)


@app.get("/api/auth/oauth-config")
def platform_auth_oauth_config(http_request: Request, response: Response):
    """Public OAuth client configuration for unified OpenRx sign-in."""
    existing = (read_csrf_token(http_request) or "").strip()
    if existing:
        csrf_token = existing
    else:
        csrf_token = _set_csrf_cookie(response)
    return {"ok": True, "csrf_token": csrf_token, **platform_oauth_config()}


@app.post("/api/auth/csrf")
def platform_auth_refresh_csrf(request: Request, response: Response):
    """Issue a fresh CSRF token for cookie-authenticated requests."""
    _require_csrf(request)
    token = _set_csrf_cookie(response)
    return {"ok": True, "csrf_token": token}


@app.post("/api/auth/oauth")
def platform_auth_oauth(request: PlatformOAuthRequest, http_request: Request, response: Response):
    """Sign in with a verified Google or Microsoft identity token."""
    _require_csrf(http_request)
    try:
        session_token, payload = platform_oauth_login(
            provider=request.provider,
            id_token=request.id_token,
            name=request.name,
        )
    except PlatformAuthError as exc:
        raise _platform_auth_error(exc)
    except RateLimitError as exc:
        raise _rate_limit_error(exc)
    csrf_token = _attach_platform_session(response, session_token)
    return {**payload, "csrf_token": csrf_token}


@app.post("/api/auth/oauth/dev")
def platform_auth_oauth_dev(request: PlatformDevOAuthRequest, http_request: Request, response: Response):
    """Local dev sign-in when OAuth client IDs are not configured."""
    _require_csrf(http_request)
    try:
        session_token, payload = platform_dev_oauth_login(provider=request.provider)
    except PlatformAuthError as exc:
        raise _platform_auth_error(exc)
    csrf_token = _attach_platform_session(response, session_token)
    return {**payload, "csrf_token": csrf_token}


@app.post("/api/auth/login")
def platform_auth_login(request: PlatformLoginRequest, http_request: Request, response: Response):
    """Sign in with email and password after the account email is verified."""
    _require_csrf(http_request)
    try:
        session_token, payload = platform_login(email=request.email, password=request.password)
    except PlatformAuthError as exc:
        raise _platform_auth_error(exc)
    except RateLimitError as exc:
        raise _rate_limit_error(exc)
    csrf_token = _attach_platform_session(response, session_token)
    return {**payload, "csrf_token": csrf_token}


@app.get("/api/auth/me")
def platform_auth_me(http_request: Request):
    """Return the signed-in platform user from the session cookie."""
    user = _current_platform_user(http_request)
    if not user:
        raise HTTPException(status_code=401, detail="Not signed in.")
    return {
        "ok": True,
        "user": user,
        "workspace_route": primary_workspace_route(user.get("roles", [])),
    }


@app.post("/api/auth/logout")
def platform_auth_logout(http_request: Request, response: Response):
    """Sign out and clear the platform session cookie."""
    _require_csrf(http_request)
    platform_logout(read_session_token(http_request))
    clear_session_cookie(response)
    response.delete_cookie(
        CSRF_COOKIE_NAME,
        path="/",
        secure=session_cookie_secure(),
        samesite="lax",
    )
    return {"ok": True}


@app.get("/api/auth/verify-email")
def platform_auth_verify_email(token: str):
    """Activate a platform account after the user clicks the verification link."""
    try:
        return platform_verify_email(token)
    except PlatformAuthError as exc:
        raise _platform_auth_error(exc)


@app.post("/api/auth/forgot-password")
def platform_auth_forgot_password(
    request: PlatformForgotPasswordRequest,
    http_request: Request,
):
    """Send a password reset link when a verified account exists."""
    _require_csrf(http_request)
    try:
        return platform_request_password_reset(email=request.email)
    except PlatformAuthError as exc:
        raise _platform_auth_error(exc)
    except RateLimitError as exc:
        raise _rate_limit_error(exc)


@app.post("/api/auth/reset-password")
def platform_auth_reset_password(
    request: PlatformResetPasswordRequest,
    http_request: Request,
):
    """Set a new password using a one-time reset token."""
    _require_csrf(http_request)
    try:
        return platform_reset_password(token=request.token, password=request.password)
    except PlatformAuthError as exc:
        raise _platform_auth_error(exc)


@app.get("/api/auth/dev-info")
def platform_auth_dev_info():
    """Expose local dev login credentials when auth email delivery is disabled."""
    info = platform_dev_auth_info()
    if not info:
        raise HTTPException(status_code=404, detail="Not available.")
    return {"ok": True, **info}


def _normalize_manual_medications(items):
    """Accept plain names or {name, strength, form, pack_size} dicts from cost intake."""
    names = []
    extras = []
    for item in items or []:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("medication") or "").strip()
            if not name:
                continue
            names.append(name)
            strength = item.get("strength") or item.get("prescribed_strength")
            form = item.get("form") or item.get("prescribed_form")
            pack_size = item.get("pack_size")
            if pack_size is None:
                pack_size = item.get("prescribed_pack_size")
            pack_label = item.get("pack_label") or item.get("sample_pack_size")
            extras.append({
                "prescribed_strength": (str(strength).strip() if strength else None) or None,
                "prescribed_form": (str(form).strip() if form else None) or None,
                "prescribed_pack_size": pack_size if pack_size is not None and pack_size != "" else None,
                "pack_label": (str(pack_label).strip() if pack_label else None) or None,
            })
        else:
            name = str(item or "").strip()
            if not name:
                continue
            names.append(name)
            extras.append({})
    return names, extras


@app.post("/api/analyze/manual")
def analyze_manual_entry(intake: ManualIntake):
    patient: dict = {
        "name": (intake.name or "").strip() or None,
        "age": intake.age,
        "sex": (intake.sex or "").strip().lower() or None,
        "conditions": [c.strip() for c in intake.conditions if c.strip()],
        "labs": {k: v for k, v in intake.labs.items() if v is not None},
    }
    # Tri-state flags: only set what the form actually answered.
    if intake.pregnant is not None:
        patient["pregnant"] = intake.pregnant
    if intake.breastfeeding is not None:
        patient["breastfeeding"] = intake.breastfeeding
    if intake.menopausal is not None:
        patient["menopausal"] = intake.menopausal
    allergies = []
    for item in intake.allergies or []:
        if isinstance(item, dict):
            allergies.append(item)
        else:
            text = str(item or "").strip()
            if text:
                allergies.append(text)
    if allergies or intake.allergies_reviewed:
        patient["allergies"] = allergies
        patient["allergies_reviewed"] = True
    if intake.weight_kg is not None:
        patient["vitals"] = {"weight_kg": intake.weight_kg}

    names, extras = _normalize_manual_medications(intake.medications)
    if not names:
        raise HTTPException(status_code=400, detail="At least one medication is required.")
    wrapped = _wrap_medication_entries(names)
    for med, extra in zip(wrapped, extras):
        strength = extra.get("prescribed_strength")
        form = extra.get("prescribed_form")
        pack_size = extra.get("prescribed_pack_size")
        pack_label = extra.get("pack_label")
        if strength:
            med["prescribed_strength"] = strength
            raw = str(med.get("raw_line") or med.get("name") or "").strip()
            if strength.lower() not in raw.lower():
                med["raw_line"] = f"{raw} {strength}".strip()
        if form:
            med["prescribed_form"] = form
        if pack_size is not None and pack_size != "":
            med["prescribed_pack_size"] = pack_size
        if pack_label:
            med["pack_label"] = pack_label
    input_result = {
        "medications": wrapped,
        "patient": patient,
        "extraction_method": "manual_entry",
        "raw_text_length": 0,
    }
    return _run_analysis(input_result=input_result)


@app.get("/api/demo-cases")
def list_demo_cases():
    return {
        "cases": [
            {"id": case["id"], "label": case["label"], "description": case["description"]}
            for case in DEMO_CASES.values()
        ],
    }


@app.post("/api/analyze/demo/{case_id}")
def analyze_demo_case(case_id: str):
    case = DEMO_CASES.get(case_id)
    if case is None or not case["file"].exists():
        raise HTTPException(status_code=404, detail=f"Unknown demo case {case_id!r}.")
    return _run_analysis(file_path=str(case["file"]))


class NoteRequest(BaseModel):
    result: dict
    note_type: str = "clinical-note"
    selected_medications: list[str] | None = None
    polish: bool = False
    # When set with polish=True, rephrase this text instead of rebuilding the note.
    draft: str | None = None


def _med_token(name: str | None) -> str:
    return (name or "").strip().lower().split()[0] if name else ""


def _medications_for_frontend(meds: list, dispositions: list) -> list[dict]:
    """Join RxNorm resolve status with regimen disposition for the med table.

    Resolve status alone ("found") is not the same as active-on-regimen —
    a Stop disposition must surface so discontinued meds aren't shown as
    merely "found" while follow-up text says they were stopped.
    """
    by_token: dict[str, dict] = {}
    for item in dispositions or []:
        token = item.get("medication_token") or _med_token(item.get("medication"))
        if token:
            by_token[token] = item

    rows = []
    for m in meds:
        token = _med_token(m.get("generic_name")) or _med_token(m.get("raw_name"))
        disp = by_token.get(token) or {}
        rows.append({
            "raw_name": m.get("raw_name"),
            "generic_name": m.get("generic_name"),
            "status": m.get("status"),
            "disposition": disp.get("disposition"),
            "disposition_display": disp.get("disposition_display"),
        })
    return rows


@app.post("/api/note")
def draft_note(request: NoteRequest):
    # Improve-wording path: rephrase an existing note without rebuilding it.
    if request.polish and (request.draft or "").strip():
        polished = polish_note(request.draft)
        return {
            "note_type": request.note_type,
            "draft": polished or request.draft,
            "polished": bool(polished),
            "llm_available": llm_available(),
        }

    renderer = NOTE_RENDERERS.get(request.note_type)
    if renderer is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown note type {request.note_type!r}. Valid: {', '.join(sorted(NOTE_RENDERERS))}",
        )

    context = build_note_context(request.result)

    # SOAP builder "select findings": narrow DTPs and plan changes to the chosen
    # medications; data-quality and monitoring content always stays.
    if request.selected_medications:
        selected = {_med_token(m) for m in request.selected_medications}
        context["drug_therapy_problems"] = [
            dtp for dtp in context["drug_therapy_problems"]
            if not dtp.get("medication") or _med_token(dtp.get("medication")) in selected
        ]
        plan = context["plan"]
        plan["changes"] = [
            change for change in plan.get("changes") or []
            if any(token in change.lower() for token in selected)
        ]

    draft = renderer(context)
    return {
        "note_type": request.note_type,
        "draft": draft,
        "polished": False,
        "llm_available": llm_available(),
    }


class NotePolishStreamRequest(BaseModel):
    draft: str = Field(min_length=1)


@app.post("/api/note/polish/stream")
def polish_note_stream(request: NotePolishStreamRequest):
    """SSE stream of AI polish tokens over a deterministic draft."""
    if not llm_available():
        raise HTTPException(status_code=503, detail="LLM polish is not configured.")

    def events():
        produced = False
        for delta in iter_polish_note(request.draft):
            produced = True
            yield f"data: {json.dumps({'delta': delta})}\n\n"
        if not produced:
            yield f"data: {json.dumps({'error': 'Polish stream produced no text.'})}\n\n"
        yield "data: {\"done\": true}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


class AssistantRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    context: dict
    audience: str = "clinician"


class MedicationQuestionRequest(BaseModel):
    """Question-driven single-medication Q&A (Minimum Information Principle)."""

    medication: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=500)
    question_id: str | None = None
    facts: dict = {}


def _prepare_assistant_context(question: str, context: dict | None, *, audience: str) -> dict:
    """Enrich patient ask answers with multi-source excerpts + equal Source links."""
    ctx = dict(context or {})
    if audience != "patient":
        return ctx
    from backend.services.ask_answer_grounding import enrich_review_ask_context

    return enrich_review_ask_context(question, ctx)


@app.post("/api/assistant")
def assistant(request: AssistantRequest):
    if not llm_available():
        return {
            "answer": None,
            "llm_available": False,
            "message": "Assistant is unavailable — GROQ_API_KEY is not configured.",
        }
    audience = "patient" if request.audience == "patient" else "clinician"
    context = _prepare_assistant_context(
        request.question,
        request.context,
        audience=audience,
    )
    answer = answer_question(
        request.question,
        context,
        audience=audience,
    )
    return {
        "answer": answer,
        "llm_available": True,
        "evidence": context.get("ask_evidence") or [],
        "message": None if answer else "The assistant could not produce an answer. Try rephrasing.",
    }


@app.post("/api/assistant/stream")
def assistant_stream(request: AssistantRequest):
    """SSE stream of live Q&A tokens grounded in engine review context."""
    if not llm_available():
        raise HTTPException(
            status_code=503,
            detail="Assistant is unavailable — GROQ_API_KEY is not configured.",
        )

    audience = "patient" if request.audience == "patient" else "clinician"
    context = _prepare_assistant_context(
        request.question.strip(),
        request.context,
        audience=audience,
    )

    def events():
        produced = False
        for delta in iter_answer_question(
            request.question.strip(),
            context,
            audience=audience,
        ):
            produced = True
            yield f"data: {json.dumps({'delta': delta})}\n\n"
        if not produced:
            yield f"data: {json.dumps({'error': 'Assistant stream produced no text.'})}\n\n"
        yield f"data: {json.dumps({'done': True, 'evidence': context.get('ask_evidence') or []})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/api/medication/question/stream")
def medication_question_stream(request: MedicationQuestionRequest):
    """
    Answer one patient medication question with Minimum Information context.

    Uses DailyMed/label excerpts and MedlinePlus parsing only — not an LLM.
    """
    from backend.services.medication_question import (
        build_medication_question_context,
        try_deterministic_medication_answer,
    )

    context = build_medication_question_context(
        medication=request.medication.strip(),
        question=request.question.strip(),
        facts=request.facts or {},
        question_id=request.question_id,
    )
    answer = try_deterministic_medication_answer(context)

    def events():
        yield f"data: {json.dumps({'delta': answer})}\n\n"
        yield f"data: {json.dumps({'done': True, 'evidence': context.get('evidence') or [], 'context': {'reference_url': context.get('reference_url'), 'medication': context.get('medication'), 'evidence': context.get('evidence') or [], 'answer_metadata': context.get('answer_metadata') or [], 'sources_checked': context.get('sources_checked') or [], 'guidance_type': context.get('guidance_type')}})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/api/medication/side-effect-symptoms")
def medication_side_effect_symptoms(medication: str = Query(..., min_length=1)):
    """Medication-specific side-effect symptom chips from MedlinePlus."""
    from backend.services.medication_question import build_side_effect_symptom_options

    name = medication.strip()
    symptoms = build_side_effect_symptom_options(name)
    return {
        "ok": True,
        "medication": name,
        "symptoms": symptoms,
        "source": "medlineplus" if symptoms else "none",
    }


def build_risk_block(executive: dict, completeness: dict) -> dict:
    """Risk for display, honoring the data-availability policy.

    Mirrors the text report: when critical labs are missing the risk is
    indeterminate (the raw label is only an estimate on available data), and
    any missing data makes the label provisional.
    """
    label = executive.get("overall_risk_label") or executive.get("overall_risk")
    missing = completeness.get("missing") or []
    blocked = completeness.get("blocked_analyses") or []

    if completeness.get("critical_labs_missing"):
        return {
            "status": "indeterminate",
            "display": "Unable to fully determine",
            "estimated_from_available_data": label,
            "reason": (
                "Critical laboratory information is unavailable"
                + (f" ({', '.join(str(b).lower() for b in blocked[:4])} not assessed)" if blocked else "")
            ),
        }
    if missing:
        return {
            "status": "provisional",
            "display": label,
            "reason": "Risk cannot be fully determined until missing data is obtained",
        }
    return {"status": "final", "display": label, "reason": None}


def build_frontend_summary(result: dict) -> dict:
    from backend.services.findings.clinical_bundle import build_clinical_analysis_bundle

    patient = result.get("patient", {})
    meds = result.get("medications", [])

    executive = result.get("executive_summary", {})
    recommendation_registry = result.get("recommendation_registry", {})
    clinical_payload = result.get("clinical_payload", {})

    completeness = clinical_payload.get("data_completeness") or result.get("data_completeness") or {}
    consistency = clinical_payload.get("data_consistency") or result.get("data_consistency") or {}
    mos_payload = clinical_payload.get("mos") or {}

    labs = patient.get("labs", {})

    lab_assessment = result.get("lab_assessment") or {}
    missing_labs = [
        {
            "lab": item.get("lab"),
            "label": item.get("label") or item.get("lab"),
            "reason": item.get("reason"),
        }
        for item in (lab_assessment.get("missing_labs") or [])
        if item.get("lab")
    ]

    score_tiers = executive.get("score_tiers", [])

    def get_score_tier(key: str):
        for item in score_tiers:
            if item.get("key") == key:
                return item.get("score")
        return None

    clinical_bundle = build_clinical_analysis_bundle(result)

    summary = {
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
        "missing_labs": missing_labs,
        "medication_count": len(meds),
        "medications": _medications_for_frontend(
            meds,
            recommendation_registry.get("medication_dispositions")
            or clinical_payload.get("medication_dispositions")
            or [],
        ),
        "mos": {
            "current": executive.get("optimization_score"),
            "current_display": executive.get("optimization_score_display"),
            "recommended": get_score_tier("recommended_regimen"),
            "projected": get_score_tier("projected_achievable"),
            "category": executive.get("score_category"),
            "provisional": bool(mos_payload.get("provisional")),
            "confidence": mos_payload.get("confidence"),
            "reliability": mos_payload.get("reliability"),
            "confidence_note": mos_payload.get("confidence_note"),
        },
        "risk": build_risk_block(executive, completeness),
        "arbitration": clinical_payload.get("arbitration") or {
            "hard_stop_count": 0,
            "warning_count": 0,
            "blocks_action": False,
            "hard_stops": [],
            "warnings": [],
        },
        "data_quality": {
            "completeness_pct": completeness.get("completeness_pct"),
            "confidence_level": completeness.get("confidence_level"),
            "reliability": completeness.get("reliability"),
            "critical_labs_missing": bool(completeness.get("critical_labs_missing")),
            "missing": [
                {
                    "key": m.get("key"),
                    "label": m.get("label"),
                    "domain": m.get("domain"),
                    "recommendation": m.get("recommendation"),
                }
                for m in completeness.get("missing") or []
            ],
            "blocked_analyses": completeness.get("blocked_analyses") or [],
            "conflicts": [
                {
                    "type": c.get("type"),
                    "severity": c.get("severity"),
                    "issue": c.get("issue"),
                    "recommendation": c.get("recommendation"),
                }
                for c in consistency.get("conflicts") or []
            ],
        },
        "cost": _cost_summary_for_frontend(result),
        "patient_messages": {
            "key_messages": (result.get("patient_report") or {}).get("key_messages") or [],
            "questions_for_your_doctor": (
                (result.get("patient_report") or {}).get("questions_for_your_doctor") or []
            ),
            "cost_note": (result.get("patient_report") or {}).get("cost_note"),
        },
        "actions": extract_actions(
            recommendation_registry,
            guideline_report=result.get("guideline_report"),
            findings_catalog=result.get("findings_catalog"),
            clinical_recommendations_report=result.get("clinical_recommendations_report"),
        ),
        "clinical_recommendations": (
            (result.get("clinical_recommendations_report") or {}).get("governed") or {}
        ).get("api")
        or [],
        "executive_summary": {
            "clinical_narrative": executive.get("clinical_narrative"),
            "overall_risk": executive.get("overall_risk"),
            "overall_risk_label": executive.get("overall_risk_label"),
            "top_priorities": executive.get("top_priorities") or [],
            "key_findings": executive.get("key_findings") or [],
            "optimization_score_display": executive.get("optimization_score_display"),
            "pill_burden": executive.get("pill_burden"),
        },
        "timeline": (result.get("patient_report") or {}).get("change_timeline"),
        "analysis_version": clinical_bundle["analysis_version"],
        "clinical_findings": clinical_bundle["clinical_findings"],
        "evidence_gate": clinical_bundle["evidence_gate"],
    }
    if result.get("governed_slice_parity") is not None:
        summary["governed_slice_parity"] = result["governed_slice_parity"]
    return summary


def _cost_summary_for_frontend(result: dict) -> dict:
    """Cash-price cost estimates for conversational Q&A and patient cards."""
    from backend.services.optimization.cost import _catalog_base_name

    def _cost_name_keys(name: str | None) -> set[str]:
        keys: set[str] = set()
        text = str(name or "").strip().lower()
        if text:
            keys.add(text)
        base = str(_catalog_base_name(name) or "").strip().lower()
        if base:
            keys.add(base)
        return keys

    cost_report = result.get("cost_optimization_report") or {}
    patient_report = result.get("patient_report") or {}
    prices = cost_report.get("medication_prices") or patient_report.get("medication_prices") or []
    slim_prices = []
    seen: set[str] = set()
    for item in prices:
        if not isinstance(item, dict):
            continue
        name = item.get("medication") or item.get("generic_name")
        if not name:
            continue
        monthly = item.get("estimated_monthly_cost")
        has_price = item.get("has_price")
        if has_price is None:
            has_price = monthly is not None
        seen.update(_cost_name_keys(name))
        generic = item.get("generic_name")
        if generic:
            seen.update(_cost_name_keys(generic))
        price_source = item.get("price_source") or item.get("source")
        slim_prices.append({
            "medication": name,
            "estimated_monthly_cost": monthly,
            "has_price": bool(has_price),
            "price_source": price_source or "Cost Plus Drugs",
            "strength": item.get("strength"),
            "match_display": item.get("match_display"),
            "catalog_product": item.get("catalog_product"),
            "catalog_price": item.get("catalog_price"),
            "form": item.get("form"),
            "prescription_kind": item.get("prescription_kind"),
            "generic_available": item.get("generic_available"),
            "equivalent_generic_product": item.get("equivalent_generic_product"),
            "quantity_label": item.get("quantity_label"),
            "days_supply_label": item.get("days_supply_label"),
        })
    # Backfill any entered meds missing from the price list (lookup failures).
    for med in result.get("medications") or []:
        if not isinstance(med, dict):
            continue
        name = med.get("raw_name") or med.get("generic_name")
        if not name:
            continue
        keys = _cost_name_keys(med.get("raw_name")) | _cost_name_keys(med.get("generic_name"))
        keys.discard("")
        if keys & seen:
            continue
        seen.update(keys)
        slim_prices.append({
            "medication": name,
            "estimated_monthly_cost": None,
            "has_price": False,
            "price_source": "Cost Plus Drugs",
        })
    opportunities = []
    for item in (cost_report.get("opportunities") or [])[:6]:
        if not isinstance(item, dict):
            continue
        opportunities.append({
            "medication": item.get("medication"),
            "issue": item.get("issue"),
            "suggestion": item.get("suggestion") or item.get("recommendation"),
            "alternative": item.get("alternative"),
            "rationale": item.get("rationale"),
            "clinical_value": item.get("clinical_value"),
            "rule_id": item.get("rule_id"),
            "structured_criterion_id": (
                item.get("structured_criterion_id") or item.get("criterion_id")
            ),
            "estimated_monthly_cost": item.get("estimated_monthly_cost"),
            "estimated_monthly_savings": item.get("estimated_monthly_savings"),
            "url": item.get("url"),
        })
    cheaper = (
        cost_report.get("cheaper_alternatives")
        or patient_report.get("cheaper_alternatives")
        or {}
    )
    slim_cheaper = []
    for item in (cheaper.get("suggestions") or [])[:5]:
        if not isinstance(item, dict):
            continue
        slim_cheaper.append({
            "kind": item.get("kind"),
            "title": item.get("title"),
            "plain_language": item.get("plain_language"),
            "alternative_name": item.get("alternative_name"),
            "alternative_strength": item.get("alternative_strength"),
            "replaces": item.get("replaces") or [],
            "current_monthly_cost": item.get("current_monthly_cost"),
            "alternative_monthly_cost": item.get("alternative_monthly_cost"),
            "estimated_monthly_savings": item.get("estimated_monthly_savings"),
            "pill_burden_reduction": item.get("pill_burden_reduction"),
            "price_source": item.get("price_source") or "Cost Plus Drugs",
            "url": item.get("url"),
            "discussion_note": item.get("discussion_note"),
        })
    return {
        "estimated_monthly_regimen_cost": cost_report.get("estimated_monthly_regimen_cost"),
        "projected_monthly_regimen_cost": cost_report.get("projected_monthly_regimen_cost"),
        "estimated_monthly_savings": cost_report.get("estimated_monthly_savings"),
        "medication_prices": slim_prices,
        "opportunities": opportunities,
        "integrity_warnings": cost_report.get("integrity_warnings") or [],
        "cheaper_alternatives": {
            "headline": cheaper.get("headline")
            or "Cheaper alternatives to discuss with your doctor or pharmacist",
            "coverage_note": cheaper.get("coverage_note"),
            "suggestion_count": len(slim_cheaper),
            "suggestions": slim_cheaper,
        } if slim_cheaper else None,
        "source": cost_report.get("source") or "Cost Plus Drugs",
        "cost_note": patient_report.get("cost_note") or cost_report.get("coverage_note"),
        "pricing_basis": (
            "Cash/generic Cost Plus proxy estimates for discussion — not insurance copays."
        ),
    }


def _priority_from_severity(severity: str | None) -> str:
    severity = (severity or "").lower()
    if severity in {"critical", "major"}:
        return "Critical"
    if severity == "high":
        return "High"
    if severity == "moderate":
        return "Medium"
    return "Low"


def _actions_from_guideline_findings(
    guideline_report: dict | None,
    findings_catalog: dict | None = None,
    clinical_recommendations_report: dict | None = None,
) -> list[dict]:
    """Surface high-value guideline optimizer findings in conversational FindingCards."""
    from backend.services.recommendations.render import (
        enrich_action_with_governed,
        governed_alternatives_for_rule,
    )
    from backend.services.reports.executive_summary import format_immediate_action

    actions: list[dict] = []
    seen_ids: set[str] = set()

    for finding in (guideline_report or {}).get("findings") or []:
        severity = (finding.get("severity") or "moderate").lower()
        if severity not in {"high", "moderate", "critical", "major"}:
            continue
        rule_id = finding.get("rule_id") or finding.get("id")
        if not rule_id or rule_id in seen_ids:
            continue
        seen_ids.add(rule_id)
        catalog_entry = None
        for entry in (findings_catalog or {}).values():
            if entry.get("rule_id") == rule_id:
                catalog_entry = entry
                break
        # Prefer non-null catalog fields (e.g. curated headlines) over stripped
        # public-report values that may be missing or explicitly null.
        payload = dict(finding or {})
        for key, value in (catalog_entry or {}).items():
            if value is not None and (payload.get(key) is None or key in {"headline", "finding_type"}):
                payload[key] = value
        meds = payload.get("matched_medications") or []
        med_label = ", ".join(str(m) for m in meds[:3] if m) or payload.get("medication") or "Regimen"
        title = format_immediate_action(med_label, {
            **payload,
            "finding_type": payload.get("finding_type")
            or payload.get("rule_type")
            or "guideline_optimization",
        })
        governed_alts = governed_alternatives_for_rule(
            clinical_recommendations_report,
            rule_id,
            surface="provider",
        )
        actions.append(enrich_action_with_governed({
            "id": f"GUIDELINE-{rule_id}",
            "priority": _priority_from_severity(severity),
            "urgency": "Urgent" if severity in {"high", "critical", "major"} else "Soon",
            "medication": med_label,
            "action": title,
            "verb": "review",
            "reason": payload.get("reason") or payload.get("rationale") or payload.get("recommendation"),
            "expected_benefit": None,
            "risk_if_ignored": None,
            "monitoring": [],
            "alternatives": governed_alts or payload.get("therapeutic_alternatives") or [],
            "evidence": payload.get("evidence") or [],
            "confidence": None,
            "confidence_label": None,
            "status": "open",
            "assigned": None,
            "due": None,
            "source": "guideline_optimizer",
            "rule_id": rule_id,
            "headline": payload.get("headline"),
        }, clinical_recommendations_report, surface="provider"))
    return actions


def _actions_from_findings_catalog(findings_catalog: dict | None) -> list[dict]:
    """
    Surface high-severity catalog findings as conversational actions.

    Recommendation registry can be empty even when pregnancy/contraindication
    engines already emitted findings — patients still need to see them.
    """
    from backend.services.reports.executive_summary import format_immediate_action

    best_by_key: dict[tuple[str, str], tuple[int, dict]] = {}

    for finding_id, entry in (findings_catalog or {}).items():
        if not isinstance(entry, dict):
            continue
        severity = str(entry.get("severity") or entry.get("priority") or "").lower()
        category = str(entry.get("category") or entry.get("finding_type") or "").lower()
        match_type = str(entry.get("match_type") or "").lower()
        headline = str(entry.get("headline") or "")
        is_reproductive = (
            category in {
                "pregnancy",
                "pregnancy_safety",
                "lactation",
                "lactation_safety",
            }
            or match_type in {
                "mothertobaby_record",
                "guideline_rag",
                "dailymed_pregnancy",
                "lactmed_record",
                "label_lactation",
                "pregnancy_dose_rule",
                "lactation_rule",
            }
        )
        is_hard = severity in {"high", "critical", "major"} or headline.lower() in {
            "contraindicated",
            "avoid",
            "do not use",
        }
        # Reproductive findings always surface for patients — they need a Source
        # link to discuss with their clinician, even at moderate severity.
        if not is_hard and not is_reproductive:
            continue

        from backend.services.clinical.pregnancy_co_sources import attach_pregnancy_co_sources

        entry = attach_pregnancy_co_sources(dict(entry))

        medication = entry.get("medication") or entry.get("display_name") or "A medicine"
        recommendation = (
            entry.get("recommendation")
            or entry.get("rationale")
            or entry.get("clinical_reason")
            or ""
        )
        med_l = str(medication).lower()
        rec_l = str(recommendation).lower()

        # Skip polluted class-overview recommendations attached to the wrong drug.
        rule_id = str(entry.get("rule_id") or "")
        if rule_id.startswith("nonsteroidal") and "methotrexate" in med_l and "nsaid" in rec_l:
            continue
        if "nsaid" in rec_l and med_l and med_l not in rec_l and "nonsteroidal" in rec_l:
            if category in {"pregnancy", "contraindication"} and med_l not in {
                "ibuprofen", "naproxen", "diclofenac", "celecoxib", "meloxicam", "ketorolac",
            }:
                continue

        quality = 0
        if med_l and med_l in rec_l:
            quality += 5
        if entry.get("match_type") in {
            "pregnancy_dose_rule",
            "mothertobaby_record",
            "guideline_rag",
            "dailymed_pregnancy",
            "lactation_rule",
            "label_contraindication",
        }:
            quality += 4
        if headline.lower() == "contraindicated":
            quality += 2
        if severity in {"critical", "major"}:
            quality += 2
        elif severity == "high":
            quality += 1

        key = (med_l, category or "finding")
        title = format_immediate_action(str(medication), {
            **entry,
            "finding_type": entry.get("finding_type") or category or "safety",
        })
        evidence = list(entry.get("evidence") or [])
        meta = entry.get("evidence_metadata") if isinstance(entry.get("evidence_metadata"), dict) else {}
        meta_url = meta.get("reference_url") or entry.get("reference_url")

        def _push_evidence(url: str | None, source: str | None) -> None:
            if not url:
                return
            if any(
                (item.get("reference_url") or item.get("url") or item.get("source_url")) == url
                for item in evidence
                if isinstance(item, dict)
            ):
                return
            evidence.append({
                "source": source or "Source",
                "reference_url": url,
                "url": url,
            })

        if meta_url:
            _push_evidence(meta_url, meta.get("source") or entry.get("source"))
        for ref in entry.get("references") or []:
            if isinstance(ref, dict):
                _push_evidence(ref.get("url") or ref.get("reference_url"), ref.get("source"))
        for ref in entry.get("supporting_references") or []:
            if not isinstance(ref, dict):
                continue
            ref_url = ref.get("url") or ref.get("reference_url")
            if not ref_url:
                continue
            # Always surface MedlinePlus as its own clickable row (dedupe by URL).
            if any(
                (item.get("reference_url") or item.get("url") or item.get("source_url")) == ref_url
                for item in evidence
                if isinstance(item, dict)
            ):
                # Upgrade an existing row with role / title when present.
                for item in evidence:
                    if not isinstance(item, dict):
                        continue
                    existing = item.get("reference_url") or item.get("url") or item.get("source_url")
                    if existing != ref_url:
                        continue
                    item.setdefault("source", ref.get("source") or "MedlinePlus")
                    item.setdefault("role", ref.get("role") or "patient_education")
                    item.setdefault("section", ref.get("section") or "Patient drug information")
                    if ref.get("title") and not item.get("document_title"):
                        item["document_title"] = ref.get("title")
                    break
                continue
            evidence.append({
                "source": ref.get("source") or "MedlinePlus",
                "reference_url": ref_url,
                "url": ref_url,
                "section": ref.get("section") or "Patient drug information",
                "document_title": ref.get("title") or ref.get("document_title"),
                "evidence_excerpt": ref.get("excerpt"),
                "role": ref.get("role") or "patient_education",
            })
        dailymed = entry.get("dailymed") if isinstance(entry.get("dailymed"), dict) else {}
        _push_evidence(dailymed.get("database_url") or dailymed.get("reference_url"), "FDA DailyMed")
        mothertobaby = entry.get("mothertobaby") if isinstance(entry.get("mothertobaby"), dict) else {}
        mtb_url = mothertobaby.get("database_url") or mothertobaby.get("reference_url")
        if mtb_url:
            mtb_excerpt = (
                mothertobaby.get("pregnancy_excerpt")
                or mothertobaby.get("pregnancy_summary")
                or mothertobaby.get("breastfeeding_excerpt")
                or mothertobaby.get("intro_excerpt")
            )
            if any(
                (item.get("reference_url") or item.get("url")) == mtb_url
                for item in evidence
                if isinstance(item, dict)
            ):
                for item in evidence:
                    if not isinstance(item, dict):
                        continue
                    if (item.get("reference_url") or item.get("url")) != mtb_url:
                        continue
                    item.setdefault("source", "MotherToBaby")
                    item.setdefault("section", "Pregnancy / breastfeeding fact sheet")
                    if mtb_excerpt and not item.get("evidence_excerpt"):
                        item["evidence_excerpt"] = mtb_excerpt
                    break
            else:
                evidence.append({
                    "source": "MotherToBaby",
                    "reference_url": mtb_url,
                    "url": mtb_url,
                    "section": "Pregnancy / breastfeeding fact sheet",
                    "evidence_excerpt": mtb_excerpt,
                    "role": "co_source",
                })
        action = {
            "id": entry.get("finding_id") or finding_id,
            "priority": _priority_from_severity(severity or "high"),
            "urgency": "Urgent" if severity in {"high", "critical", "major"} else "Soon",
            "medication": medication,
            "action": title,
            "verb": "review",
            "reason": recommendation,
            "plain_language": recommendation,
            "expected_benefit": None,
            "risk_if_ignored": entry.get("potential_consequence"),
            "monitoring": entry.get("monitoring") or [],
            "alternatives": [],
            "evidence": evidence,
            "evidence_metadata": meta or None,
            "reference_url": meta_url,
            "source_label": (
                meta.get("source")
                or entry.get("source")
                or ((entry.get("evidence_sources") or [None])[0])
                or "Source"
            ),
            "evidence_domain": entry.get("evidence_domain"),
            "evidence_source": entry.get("evidence_source"),
            "evidence_document": entry.get("evidence_document"),
            "evidence_version": entry.get("evidence_version"),
            "evidence_url": entry.get("evidence_url") or meta_url,
            "supporting_references": entry.get("supporting_references") or [],
            "mothertobaby": mothertobaby or None,
            "medlineplus_status": entry.get("medlineplus_status"),
            "section": entry.get("section") or (
                (entry.get("evidence") or [{}])[0].get("section")
                if entry.get("evidence") else None
            ),
            "confidence": None,
            "confidence_label": None,
            "status": "open",
            "assigned": None,
            "due": None,
            "source": "findings_catalog",
            "category": category,
            "headline": headline,
            "rule_id": entry.get("rule_id"),
            "match_type": entry.get("match_type"),
        }
        prior = best_by_key.get(key)
        if prior is None:
            best_by_key[key] = (quality, action)
        elif quality > prior[0]:
            from backend.services.clinical.pregnancy_co_sources import merge_pregnancy_action_evidence

            merged = merge_pregnancy_action_evidence(action, prior[1]) if is_reproductive else action
            best_by_key[key] = (quality, merged)
        else:
            from backend.services.clinical.pregnancy_co_sources import merge_pregnancy_action_evidence

            merged = merge_pregnancy_action_evidence(prior[1], action) if is_reproductive else prior[1]
            best_by_key[key] = (prior[0], merged)

    return [item for _, item in best_by_key.values()]


def extract_actions(
    recommendation_registry: dict,
    *,
    guideline_report: dict | None = None,
    findings_catalog: dict | None = None,
    clinical_recommendations_report: dict | None = None,
) -> list[dict]:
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
                "medication": item.get("medication"),
                "action": action.get("display") or item.get("title"),
                "verb": action.get("verb"),
                "reason": item.get("reason"),
                "expected_benefit": item.get("expected_benefit"),
                "risk_if_ignored": item.get("risk_if_ignored"),
                "monitoring": item.get("monitoring") or [],
                "alternatives": item.get("alternatives") or [],
                "evidence": item.get("evidence") or [],
                "evidence_metadata": item.get("evidence_metadata"),
                "reference_url": item.get("reference_url")
                or ((item.get("evidence_metadata") or {}).get("reference_url")),
                "confidence": confidence.get("percent"),
                "confidence_label": confidence.get("label"),
                "status": item.get("status"),
                "assigned": item.get("assigned_to") or item.get("assigned"),
                "due": item.get("due_date") or item.get("due"),
            })

    existing_ids = {a.get("id") for a in actions if a.get("id")}
    existing_rule_ids = {a.get("rule_id") for a in actions if a.get("rule_id")}
    existing_titles = {(a.get("action") or "").lower() for a in actions}
    existing_med_actions = {
        ((a.get("medication") or "").lower(), (a.get("action") or "").lower())
        for a in actions
    }

    # Prefer guideline optimizer actions before raw catalog fallback.
    guideline_actions = _actions_from_guideline_findings(
        guideline_report,
        findings_catalog,
        clinical_recommendations_report,
    )
    for item in guideline_actions:
        title = (item.get("action") or "").lower()
        if title and title in existing_titles:
            continue
        if item.get("id") in existing_ids:
            continue
        if item.get("rule_id") and item.get("rule_id") in existing_rule_ids:
            continue
        actions.append(item)
        existing_ids.add(item.get("id"))
        if item.get("rule_id"):
            existing_rule_ids.add(item.get("rule_id"))
        existing_titles.add(title)
        existing_med_actions.add(
            ((item.get("medication") or "").lower(), title)
        )

    for item in _actions_from_findings_catalog(findings_catalog):
        if item.get("id") in existing_ids:
            continue
        if item.get("rule_id") and item.get("rule_id") in existing_rule_ids:
            continue
        key = ((item.get("medication") or "").lower(), (item.get("action") or "").lower())
        if key in existing_med_actions:
            continue
        title = (item.get("action") or "").lower()
        if title and title in existing_titles:
            continue
        actions.append(item)
        existing_ids.add(item.get("id"))
        if item.get("rule_id"):
            existing_rule_ids.add(item.get("rule_id"))
        existing_titles.add(title)
        existing_med_actions.add(key)

    priority_rank = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    actions.sort(key=lambda item: (priority_rank.get(item.get("priority") or "Low", 9), item.get("id") or ""))
    return actions


# ── Knowledge Management (Phase 3.3) ───────────────────────────────────────────

class KnowledgeReviewRequest(BaseModel):
    disposition: str = Field(..., description="reviewed or rejected")


class KnowledgePromoteRequest(BaseModel):
    guideline_id: str
    candidate_ids: list[str]
    snapshot_id: str
    description: str = "Promoted via Knowledge Management UI"


class KnowledgeActivateRequest(BaseModel):
    snapshot_id: str


class KnowledgeSourceVerifyRequest(BaseModel):
    action: str = Field(..., description="verify | replace_and_verify | needs_review | invalid")
    new_original_source_url: str | None = None
    reason: str | None = None
    source_url_method: str | None = None


def _require_clinician(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    provider = validate_session(_bearer_token(authorization))
    if not provider:
        raise HTTPException(status_code=401, detail="Invalid or expired session.")
    return provider


@app.get("/api/clinician/inbox")
def clinician_submission_inbox(
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    return {"ok": True, "submissions": list_clinician_inbox(provider["id"])}


@app.delete("/api/clinician/inbox/{submission_id}")
def clinician_dismiss_inbox_submission(
    submission_id: str,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        submission = dismiss_clinician_submission(provider["id"], submission_id)
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "submission": submission}


@app.get("/api/clinician/inbox/{submission_id}")
def clinician_submission_detail(
    submission_id: str,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        submission = get_clinician_submission(provider["id"], submission_id)
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "submission": submission}


@app.post("/api/clinician/inbox/{submission_id}/view")
def clinician_view_submission(
    submission_id: str,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        submission = mark_submission_viewed(provider["id"], submission_id)
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "submission": submission}


@app.post("/api/clinician/inbox/{submission_id}/decision")
def clinician_decide_submission(
    submission_id: str,
    request: ClinicianSubmissionDecisionRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        submission = decide_submission(
            provider["id"],
            submission_id,
            action=request.action,
            note=request.note,
        )
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "submission": submission}


@app.post("/api/clinician/inbox/{submission_id}/complete")
def clinician_complete_submission(
    submission_id: str,
    request: ClinicianSubmissionCompleteRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        submission = complete_submission(
            provider["id"],
            submission_id,
            note=request.note,
            actor=_registry_actor(provider),
        )
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "submission": submission}


@app.get("/api/patient/submissions/{submission_id}/completion-pdf")
def patient_completion_pdf(
    submission_id: str,
    authorization: str | None = Header(default=None),
):
    try:
        patient_id = resolve_patient_id(_bearer_token(authorization))
        path, filename = get_completion_pdf(submission_id, patient_id=patient_id)
    except PatientAuthError as exc:
        raise _patient_auth_error(exc)
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=filename,
        content_disposition_type="attachment",
    )


@app.get("/api/clinician/inbox/{submission_id}/completion-pdf")
def clinician_completion_pdf(
    submission_id: str,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        path, filename = get_completion_pdf(submission_id, clinician_id=provider["id"])
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=filename,
        content_disposition_type="attachment",
    )


@app.get("/api/clinician/inbox/{submission_id}/messages")
def clinician_submission_messages(
    submission_id: str,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        messages = list_submission_messages(submission_id, clinician_id=provider["id"])
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "messages": messages}


@app.post("/api/clinician/inbox/{submission_id}/messages")
def clinician_send_submission_message(
    submission_id: str,
    request: SubmissionMessageRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        message = create_submission_message(
            submission_id,
            sender_role="clinician",
            sender_id=provider["id"],
            body=request.body,
        )
    except HandoffError as exc:
        _handle_handoff_error(exc)
    return {"ok": True, "message": message}


def _knowledge_actor_identity(user: dict[str, Any]) -> str:
    return user.get("email") or f"account:{user.get('id')}"


@app.get("/api/knowledge/dashboard")
def knowledge_dashboard(http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import build_knowledge_dashboard

    return build_knowledge_dashboard()


@app.get("/api/knowledge/snapshots")
def knowledge_snapshots(http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import list_snapshot_history

    return {"snapshots": list_snapshot_history()}


@app.get("/api/knowledge/snapshots/active")
def knowledge_active_snapshot(http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import get_active_snapshot_status

    return get_active_snapshot_status()


@app.post("/api/knowledge/snapshots/activate")
def knowledge_activate_snapshot(
    request: KnowledgeActivateRequest,
    http_request: Request,
):
    _require_permission(http_request, PERM_KM_ACTIVATE)
    from backend.services.knowledge.management import activate_snapshot

    try:
        return activate_snapshot(request.snapshot_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/knowledge/snapshots/rollback")
def knowledge_rollback_snapshot(http_request: Request):
    _require_permission(http_request, PERM_KM_ACTIVATE)
    from backend.services.knowledge.management import rollback_activation

    return rollback_activation()


@app.get("/api/knowledge/candidates")
def knowledge_candidate_packages(http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import list_candidate_packages

    return {"packages": list_candidate_packages()}


@app.get("/api/knowledge/candidates/{guideline_id}")
def knowledge_candidates_for_guideline(
    guideline_id: str,
    http_request: Request,
):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import list_candidates_for_guideline

    return {"guideline_id": guideline_id, "candidates": list_candidates_for_guideline(guideline_id)}


@app.get("/api/knowledge/ops/substance/{snapshot_id}")
def knowledge_substance_ops_dashboard(
    snapshot_id: str,
    http_request: Request,
    criterion_id: str | None = None,
):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import build_substance_knowledge_ops_dashboard

    try:
        return build_substance_knowledge_ops_dashboard(snapshot_id, criterion_id=criterion_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/knowledge/candidates/{guideline_id}/{candidate_id}")
def knowledge_candidate_detail(
    guideline_id: str,
    candidate_id: str,
    http_request: Request,
):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import get_candidate_detail

    try:
        return get_candidate_detail(guideline_id, candidate_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/knowledge/candidates/{guideline_id}/{candidate_id}/review")
def knowledge_review_candidate(
    guideline_id: str,
    candidate_id: str,
    request: KnowledgeReviewRequest,
    http_request: Request,
):
    user = _require_permission(http_request, PERM_KM_REVIEW)
    from backend.services.knowledge.management import review_candidate

    try:
        return review_candidate(
            guideline_id,
            candidate_id,
            disposition=request.disposition,
            reviewer_identity=_knowledge_actor_identity(user),
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/knowledge/promote")
def knowledge_promote_candidates(
    request: KnowledgePromoteRequest,
    http_request: Request,
):
    user = _require_permission(http_request, PERM_KM_PROMOTE)
    from backend.services.knowledge.management import promote_candidates

    try:
        return promote_candidates(
            request.guideline_id,
            request.candidate_ids,
            snapshot_id=request.snapshot_id,
            description=request.description,
            reviewer_identity=_knowledge_actor_identity(user),
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/knowledge/registry")
def knowledge_migration_registry(http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import get_migration_registry_summary

    return get_migration_registry_summary()


@app.get("/api/knowledge/feature-flags")
def knowledge_feature_flags(http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import get_runtime_feature_flags

    return {"flags": get_runtime_feature_flags()}


@app.get("/api/knowledge/health")
def knowledge_production_health(http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.production_ops import build_production_health_report

    return build_production_health_report()


@app.post("/api/knowledge/production/bootstrap")
def knowledge_production_bootstrap(http_request: Request):
    _require_permission(http_request, PERM_KM_ACTIVATE)
    from backend.services.knowledge.production_ops import bootstrap_production_operations

    return bootstrap_production_operations(activate_snapshot=True)


@app.get("/api/knowledge/promotions")
def knowledge_promotion_history(
    http_request: Request,
    guideline_id: str | None = Query(default=None),
):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import list_promotion_history

    return {"promotions": list_promotion_history(guideline_id)}


@app.get("/api/knowledge/provenance/{criterion_id}")
def knowledge_provenance(
    criterion_id: str,
    http_request: Request,
):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.management import get_provenance_for_criterion

    try:
        return get_provenance_for_criterion(criterion_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/knowledge/sources")
def knowledge_sources_dashboard(http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.source_verification import list_knowledge_sources_for_dashboard

    return list_knowledge_sources_for_dashboard()


@app.post("/api/knowledge/sources")
async def knowledge_source_create(
    http_request: Request,
    file: UploadFile = File(...),
    source_id: str = Form(...),
    title: str = Form(...),
    organization: str = Form(...),
    clinical_domain: str = Form(...),
    organization_slug: str | None = Form(default=None),
    version: str | None = Form(default=None),
    original_source_url: str | None = Form(default=None),
    navigation_url: str | None = Form(default=None),
):
    user = _require_permission(http_request, PERM_KM_REVIEW)
    _require_csrf(http_request)
    from backend.services.knowledge.source_intake import (
        SourceIntakeError,
        create_knowledge_source_from_pdf,
    )

    filename = (file.filename or "").lower()
    if not filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="A PDF file is required.")

    pdf_bytes = await file.read()
    try:
        return create_knowledge_source_from_pdf(
            pdf_bytes=pdf_bytes,
            source_id=source_id,
            title=title,
            organization=organization,
            clinical_domain=clinical_domain,
            organization_slug=organization_slug,
            version=version,
            original_source_url=original_source_url,
            navigation_url=navigation_url,
            reviewer_identity=_knowledge_actor_identity(user),
        )
    except SourceIntakeError as exc:
        message = str(exc)
        status_code = 409 if message.endswith("_exists") or "exists" in message else 400
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/api/knowledge/sources/{source_id}")
def knowledge_source_detail(source_id: str, http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.source_verification import get_knowledge_source_detail

    try:
        return get_knowledge_source_detail(source_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/knowledge/sources/{source_id}/pdf")
def knowledge_source_pdf(source_id: str, http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.source_verification import resolve_source_pdf_path

    try:
        pdf_path = resolve_source_pdf_path(source_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename="source.pdf",
        content_disposition_type="inline",
    )


@app.post("/api/knowledge/sources/{source_id}/pdf")
async def knowledge_source_replace_pdf(
    source_id: str,
    http_request: Request,
    file: UploadFile = File(...),
    reason: str | None = Form(default=None),
    reextract_url: str = Form(default="true"),
):
    user = _require_permission(http_request, PERM_KM_REVIEW)
    _require_csrf(http_request)
    from backend.services.knowledge.source_intake import (
        SourceIntakeError,
        replace_knowledge_source_pdf,
    )

    filename = (file.filename or "").lower()
    if not filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="A PDF file is required.")

    pdf_bytes = await file.read()
    should_reextract = str(reextract_url).strip().lower() not in {"false", "0", "no"}
    try:
        return replace_knowledge_source_pdf(
            source_id=source_id,
            pdf_bytes=pdf_bytes,
            reviewer_identity=_knowledge_actor_identity(user),
            reason=reason,
            reextract_url=should_reextract,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SourceIntakeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/knowledge/sources/{source_id}/verify")
def knowledge_source_verify(
    source_id: str,
    request: KnowledgeSourceVerifyRequest,
    http_request: Request,
):
    user = _require_permission(http_request, PERM_KM_REVIEW)
    from backend.services.knowledge.source_verification import apply_verification_action

    try:
        return apply_verification_action(
            source_id,
            action=request.action,  # type: ignore[arg-type]
            reviewer_identity=_knowledge_actor_identity(user),
            new_original_source_url=request.new_original_source_url,
            reason=request.reason,
            source_url_method=request.source_url_method,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/knowledge/substance-intake")
def knowledge_substance_intake_dashboard(
    http_request: Request,
    import_method: str | None = None,
    review_status: str | None = None,
):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.substance_source_dashboard import list_substance_intake_for_dashboard

    return list_substance_intake_for_dashboard(
        import_method=import_method,
        review_status=review_status,
    )


@app.get("/api/knowledge/substance-intake/{source_id}")
def knowledge_substance_intake_detail(source_id: str, http_request: Request):
    _require_permission(http_request, PERM_KM_VIEW)
    from backend.services.knowledge.substance_source_dashboard import get_substance_intake_record

    try:
        return get_substance_intake_record(source_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/knowledge/substance-intake/manual")
async def knowledge_substance_intake_manual(
    http_request: Request,
    file: UploadFile = File(...),
    source_url: str = Form(...),
    publisher: str = Form(...),
    source_type: str = Form(...),
    title: str | None = Form(default=None),
    document_identifier: str | None = Form(default=None),
    document_version: str | None = Form(default=None),
    publication_date: str | None = Form(default=None),
    expected_hash: str | None = Form(default=None),
    dry_run: str = Form(default="false"),
):
    _require_permission(http_request, PERM_KM_REVIEW)
    _require_csrf(http_request)
    import tempfile

    from backend.services.knowledge.sources.substance_related_risk.manual_intake import (
        import_substance_source_manual,
    )

    filename = (file.filename or "").lower()
    if not (filename.endswith(".pdf") or filename.endswith(".html") or filename.endswith(".htm")):
        raise HTTPException(status_code=400, detail="A PDF or HTML file is required.")

    payload = await file.read()
    suffix = Path(filename).suffix or ".bin"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(payload)
        tmp_path = Path(tmp.name)

    try:
        report = import_substance_source_manual(
            file_path=tmp_path,
            source_url=source_url,
            publisher=publisher,
            source_type=source_type,
            title=title,
            document_identifier=document_identifier,
            document_version=document_version,
            publication_date=publication_date,
            expected_hash=expected_hash,
            dry_run=str(dry_run).strip().lower() in {"true", "1", "yes"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    return report.to_dict()


# ---------------------------------------------------------------------------
# Clinician patient registry (server-authoritative lifecycle)
# ---------------------------------------------------------------------------

from backend.services.clinical.clinician_registry import (  # noqa: E402
    RegistryError,
    archive_patient as registry_archive_patient,
    complete_review as registry_complete_review,
    create_patient as registry_create_patient,
    create_review as registry_create_review,
    delete_patient as registry_delete_patient,
    get_patient as registry_get_patient,
    get_review as registry_get_review,
    list_audit_events as registry_list_audit_events,
    list_patients as registry_list_patients,
    merge_patients as registry_merge_patients,
    restore_patient as registry_restore_patient,
    update_patient_display_name as registry_update_patient_display_name,
    update_review_draft as registry_update_review_draft,
)


def _registry_actor(provider: dict[str, Any]) -> str:
    return provider.get("email") or f"clinician:{provider.get('id')}"


def _handle_registry_error(exc: RegistryError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


class RegistryPatientCreateRequest(BaseModel):
    display_name: str
    environment: str = "production"
    assigned_clinician: str | None = None
    demographics: dict[str, Any] | None = None
    date_of_birth: str | None = None
    medical_record_number: str | None = None
    contact: dict[str, Any] | None = None


class RegistryPatientUpdateRequest(BaseModel):
    display_name: str
    record_version: int | None = None


class RegistryReviewCreateRequest(BaseModel):
    status: str = "draft"
    intake_profile: dict[str, Any] | None = None
    workspace: dict[str, Any] | None = None
    intake_step: str | None = None
    report: dict[str, Any] | None = None
    based_on_review_id: str | None = None
    review_id: str | None = None


class RegistryReviewDraftRequest(BaseModel):
    intake_profile: dict[str, Any] | None = None
    workspace: dict[str, Any] | None = None
    intake_step: str | None = None
    record_version: int | None = None


class RegistryReviewCompleteRequest(BaseModel):
    report: dict[str, Any]
    intake_profile: dict[str, Any] | None = None
    workspace: dict[str, Any] | None = None
    record_version: int | None = None


class RegistryArchiveRequest(BaseModel):
    reason: str
    record_version: int | None = None


class RegistryMergeRequest(BaseModel):
    source_patient_id: str
    target_patient_id: str
    source_version: int | None = None
    target_version: int | None = None


@app.get("/api/clinician/registry")
def clinician_registry_snapshot(
    authorization: str | None = Header(default=None),
    include_demo: bool = Query(default=True),
    include_archived: bool = Query(default=True),
    audit_limit: int = Query(default=50, ge=1, le=200),
):
    provider = _require_clinician(authorization)
    from backend.services.clinical.clinician_registry import get_registry_snapshot

    try:
        return get_registry_snapshot(
            provider["id"],
            include_demo=include_demo,
            include_archived=include_archived,
            audit_limit=audit_limit,
        )
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.get("/api/clinician/patients")
def clinician_registry_list_patients(
    authorization: str | None = Header(default=None),
    include_demo: bool = Query(default=True),
    include_archived: bool = Query(default=True),
):
    provider = _require_clinician(authorization)
    try:
        return registry_list_patients(
            provider["id"],
            include_demo=include_demo,
            include_archived=include_archived,
        )
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.post("/api/clinician/patients")
def clinician_registry_create_patient(
    request: RegistryPatientCreateRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        patient = registry_create_patient(
            provider["id"],
            display_name=request.display_name,
            environment=request.environment,
            assigned_clinician=request.assigned_clinician,
            demographics=request.demographics,
            date_of_birth=request.date_of_birth,
            medical_record_number=request.medical_record_number,
            contact=request.contact,
            actor=_registry_actor(provider),
        )
        return {"patient": patient}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.get("/api/clinician/patients/{patient_id}")
def clinician_registry_get_patient(
    patient_id: str,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        return {"patient": registry_get_patient(provider["id"], patient_id)}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.patch("/api/clinician/patients/{patient_id}")
def clinician_registry_update_patient(
    patient_id: str,
    request: RegistryPatientUpdateRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        patient = registry_update_patient_display_name(
            provider["id"],
            patient_id,
            display_name=request.display_name,
            actor=_registry_actor(provider),
            expected_version=request.record_version,
        )
        return {"patient": patient}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.post("/api/clinician/patients/{patient_id}/archive")
def clinician_registry_archive_patient(
    patient_id: str,
    request: RegistryArchiveRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        patient = registry_archive_patient(
            provider["id"],
            patient_id,
            reason=request.reason,
            actor=_registry_actor(provider),
            expected_version=request.record_version,
        )
        return {"patient": patient}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.post("/api/clinician/patients/{patient_id}/restore")
def clinician_registry_restore_patient(
    patient_id: str,
    authorization: str | None = Header(default=None),
    record_version: int | None = Query(default=None),
):
    provider = _require_clinician(authorization)
    try:
        patient = registry_restore_patient(
            provider["id"],
            patient_id,
            actor=_registry_actor(provider),
            expected_version=record_version,
        )
        return {"patient": patient}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.delete("/api/clinician/patients/{patient_id}")
def clinician_registry_delete_patient(
    patient_id: str,
    authorization: str | None = Header(default=None),
    record_version: int | None = Query(default=None),
):
    provider = _require_clinician(authorization)
    try:
        result = registry_delete_patient(
            provider["id"],
            patient_id,
            actor=_registry_actor(provider),
            expected_version=record_version,
        )
        dismiss_submissions_for_clinician_patient(provider["id"], patient_id)
        return result
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.post("/api/clinician/patients/merge")
def clinician_registry_merge_patients(
    request: RegistryMergeRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        patient = registry_merge_patients(
            provider["id"],
            request.source_patient_id,
            request.target_patient_id,
            actor=_registry_actor(provider),
            source_version=request.source_version,
            target_version=request.target_version,
        )
        return {"patient": patient}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.get("/api/clinician/patients/{patient_id}/reviews")
def clinician_registry_list_reviews(
    patient_id: str,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        patient = registry_get_patient(provider["id"], patient_id)
        return {"reviews": patient.get("reviews") or []}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.post("/api/clinician/patients/{patient_id}/reviews")
def clinician_registry_create_review(
    patient_id: str,
    request: RegistryReviewCreateRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        review = registry_create_review(
            provider["id"],
            patient_id,
            status=request.status,
            intake_profile=request.intake_profile,
            workspace=request.workspace,
            intake_step=request.intake_step,
            report=request.report,
            based_on_review_id=request.based_on_review_id,
            actor=_registry_actor(provider),
            review_id=request.review_id,
        )
        return {"review": review}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.get("/api/clinician/reviews/{review_id}")
def clinician_registry_get_review(
    review_id: str,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        return {"review": registry_get_review(provider["id"], review_id)}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.post("/api/clinician/reviews/{review_id}/complete")
def clinician_registry_complete_review(
    review_id: str,
    request: RegistryReviewCompleteRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        review = registry_complete_review(
            provider["id"],
            review_id,
            report=request.report,
            intake_profile=request.intake_profile,
            workspace=request.workspace,
            actor=_registry_actor(provider),
            expected_version=request.record_version,
        )
        return {"review": review}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.post("/api/clinician/reviews/{review_id}/draft")
def clinician_registry_update_review_draft(
    review_id: str,
    request: RegistryReviewDraftRequest,
    authorization: str | None = Header(default=None),
):
    provider = _require_clinician(authorization)
    try:
        review = registry_update_review_draft(
            provider["id"],
            review_id,
            intake_profile=request.intake_profile,
            workspace=request.workspace,
            intake_step=request.intake_step,
            actor=_registry_actor(provider),
            expected_version=request.record_version,
        )
        return {"review": review}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.post("/api/clinician/reviews/{review_id}/follow-up")
def clinician_registry_create_follow_up_review(
    review_id: str,
    authorization: str | None = Header(default=None),
):
    """Create a new draft review derived from a completed review (immutable source)."""
    provider = _require_clinician(authorization)
    try:
        source = registry_get_review(provider["id"], review_id)
        review = registry_create_review(
            provider["id"],
            source["patientId"],
            status="draft",
            intake_profile=source.get("intakeProfile"),
            based_on_review_id=review_id,
            actor=_registry_actor(provider),
        )
        return {"review": review, "basedOnReviewId": review_id}
    except RegistryError as exc:
        _handle_registry_error(exc)


@app.get("/api/clinician/audit-events")
def clinician_registry_audit_events(
    authorization: str | None = Header(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None),
):
    provider = _require_clinician(authorization)
    try:
        return registry_list_audit_events(
            provider["id"],
            limit=limit,
            offset=offset,
            action=action,
        )
    except RegistryError as exc:
        _handle_registry_error(exc)


# SPA last so ``/{path}`` never shadows ``/api/...`` (Docker / single-host Render).
from backend.spa import mount_frontend_spa  # noqa: E402

mount_frontend_spa(app)
