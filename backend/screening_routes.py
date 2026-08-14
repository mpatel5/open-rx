"""FastAPI routes for governed optional screening workflows."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from backend.services.identity.clinician_auth import validate_session as validate_clinician_session
from backend.services.identity.patient_auth import validate_session as validate_patient_session
from backend.services.knowledge.sources.screening.workflow import ScreeningWorkflow, ScreeningWorkflowError

router = APIRouter(prefix="/api/screening", tags=["screening"])


class ScreeningSessionStartRequest(BaseModel):
    instrument_id: str
    guest_session_id: str | None = None
    clinician_review_id: str | None = None
    consent_or_acknowledgment: bool = False
    patient_facts: dict[str, Any] | None = None
    demographic_sex: str | None = None


class ScreeningOfferDeclineRequest(BaseModel):
    instrument_id: str
    guest_session_id: str | None = None
    clinician_review_id: str | None = None


class ScreeningClinicianOfferRequest(BaseModel):
    instrument_id: str
    offer_kind: str = "initial_offer"
    guest_session_id: str | None = None
    clinician_review_id: str | None = None
    patient_id: str | None = None
    actor_id: str | None = None
    actor_role: str | None = "clinician"
    actor_display_name: str | None = None


class ScreeningResponseRequest(BaseModel):
    question_id: str
    response: Any


class ScreeningCompleteRequest(BaseModel):
    final_confirmation: bool = False


def _workflow() -> ScreeningWorkflow:
    return ScreeningWorkflow()


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    return token or None


def _patient_id_from_auth(authorization: str | None) -> str | None:
    token = _bearer_token(authorization)
    if not token:
        return None
    try:
        patient = validate_patient_session(token)
    except Exception:
        return None
    if not patient:
        return None
    return str(patient.get("id") or patient.get("patient_id") or "")


def _require_clinician(authorization: str | None) -> dict[str, Any]:
    token = _bearer_token(authorization)
    provider = validate_clinician_session(token) if token else None
    if not provider:
        raise HTTPException(status_code=401, detail="clinician_auth_required")
    return provider


def _patient_facts_from_request(request: ScreeningSessionStartRequest) -> dict[str, Any]:
    facts = dict(request.patient_facts or {})
    sex = str(request.demographic_sex or "").strip().lower()
    if sex in {"male", "female"}:
        demographic = list(facts.get("demographic") or [])
        demographic = [entry for entry in demographic if str(entry.get("code") or "") != "sex"]
        demographic.append({"code": "sex", "value": sex})
        facts["demographic"] = demographic
    return facts


@router.get("/instruments/{instrument_id}/availability")
def screening_instrument_availability(instrument_id: str) -> dict[str, Any]:
    return _workflow().availability(instrument_id)


@router.post("/sessions")
def screening_start_session(
    request: ScreeningSessionStartRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    patient_id = _patient_id_from_auth(authorization)
    try:
        return _workflow().start_session(
            instrument_id=request.instrument_id,
            patient_id=patient_id,
            guest_session_id=request.guest_session_id,
            clinician_review_id=request.clinician_review_id,
            consent_or_acknowledgment=request.consent_or_acknowledgment,
            patient_facts=_patient_facts_from_request(request),
            offer_context={
                "started_via": "patient_optional_start",
                "clinician_review_id": request.clinician_review_id,
                "guest_session_id": request.guest_session_id,
            },
        )
    except ScreeningWorkflowError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc


@router.post("/offers/decline")
def screening_decline_offer(
    request: ScreeningOfferDeclineRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    patient_id = _patient_id_from_auth(authorization)
    # Prevent unauthenticated callers from writing declines against a bare review id.
    if request.clinician_review_id and not patient_id and not request.guest_session_id:
        raise HTTPException(status_code=400, detail="screening_decline_context_required")
    if not patient_id and not request.guest_session_id and not request.clinician_review_id:
        raise HTTPException(status_code=400, detail="screening_decline_context_required")
    try:
        return _workflow().decline_offer(
            instrument_id=request.instrument_id,
            patient_id=patient_id,
            guest_session_id=request.guest_session_id,
            clinician_review_id=request.clinician_review_id,
        )
    except ScreeningWorkflowError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc


def _assert_clinician_offer_authorization(
    provider: dict[str, Any],
    *,
    clinician_review_id: str | None,
    patient_id: str | None,
) -> None:
    """When registry-backed IDs are used, require ownership by the authenticated clinician."""
    from backend.services.clinical.clinician_registry import RegistryError, get_patient, get_review

    clinician_id = provider.get("id")
    if clinician_id is None:
        raise HTTPException(status_code=403, detail="clinician_offer_forbidden")
    try:
        clinician_id_int = int(clinician_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=403, detail="clinician_offer_forbidden") from exc

    if clinician_review_id:
        try:
            get_review(clinician_id_int, str(clinician_review_id))
            return
        except RegistryError:
            # Non-registry / demo case review ids fall through to patient ownership or
            # authenticated guest-scoped offer (residual risk documented in privacy evidence).
            pass

    if patient_id:
        try:
            get_patient(clinician_id_int, str(patient_id))
        except RegistryError as exc:
            raise HTTPException(status_code=403, detail="clinician_offer_forbidden") from exc


@router.post("/offers/clinician")
def screening_clinician_offer(
    request: ScreeningClinicianOfferRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """Clinician-initiated optional offer or re-offer. Never creates a TAPS score."""
    provider = _require_clinician(authorization)
    if not request.clinician_review_id and not request.patient_id and not request.guest_session_id:
        raise HTTPException(status_code=400, detail="screening_context_required")
    if request.offer_kind not in {"initial_offer", "reoffer"}:
        raise HTTPException(status_code=400, detail="invalid_offer_kind")
    _assert_clinician_offer_authorization(
        provider,
        clinician_review_id=request.clinician_review_id,
        patient_id=request.patient_id,
    )
    actor_id = request.actor_id or str(provider.get("id") or "")
    try:
        return _workflow().clinician_offer(
            instrument_id=request.instrument_id,
            offer_kind=request.offer_kind,
            patient_id=request.patient_id,
            guest_session_id=request.guest_session_id,
            clinician_review_id=request.clinician_review_id,
            actor={
                "actor_id": actor_id,
                "actor_role": request.actor_role or "clinician",
                "actor_display_name": request.actor_display_name
                or provider.get("display_name")
                or provider.get("name")
                or provider.get("email"),
            },
        )
    except ScreeningWorkflowError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc


@router.get("/sessions/{session_id}")
def screening_get_session(
    session_id: str,
    screening_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    patient_id = _patient_id_from_auth(authorization)
    if not screening_session_token and not patient_id:
        raise HTTPException(status_code=401, detail="screening_session_token_required")
    workflow = _workflow()
    session = workflow.store.get_session(
        session_id,
        owner_token=screening_session_token,
        patient_id=patient_id,
        include_responses=True,
    )
    if session is None:
        raise HTTPException(status_code=404, detail="session_not_found")
    # Cross-context isolation: authenticated patient may only see own sessions.
    if patient_id and session.get("patient_id") and str(session.get("patient_id")) != str(patient_id):
        raise HTTPException(status_code=403, detail="session_forbidden")
    payload: dict[str, Any] = {"session": session}
    if session.get("status") == "in_progress":
        internal = workflow.store.get_session_internal(session_id)
        if internal is not None:
            instrument = workflow._load_pinned_instrument(internal)
            payload["next"] = workflow.engine.next_items(
                instrument=instrument,
                responses=internal.get("responses") or {},
                patient_facts=internal.get("patient_facts") or {},
            )
    return payload


@router.post("/sessions/{session_id}/responses")
def screening_submit_response(
    session_id: str,
    request: ScreeningResponseRequest,
    screening_session_token: str | None = Header(default=None),
) -> dict[str, Any]:
    if not screening_session_token:
        raise HTTPException(status_code=401, detail="screening_session_token_required")
    try:
        return _workflow().submit_response(
            session_id=session_id,
            owner_token=screening_session_token,
            question_id=request.question_id,
            response=request.response,
        )
    except ScreeningWorkflowError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc


@router.post("/sessions/{session_id}/complete")
def screening_complete_session(
    session_id: str,
    request: ScreeningCompleteRequest,
    screening_session_token: str | None = Header(default=None),
) -> dict[str, Any]:
    if not screening_session_token:
        raise HTTPException(status_code=401, detail="screening_session_token_required")
    try:
        return _workflow().complete_session(
            session_id=session_id,
            owner_token=screening_session_token,
            final_confirmation=request.final_confirmation,
        )
    except ScreeningWorkflowError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc


@router.post("/sessions/{session_id}/decline")
def screening_decline_session(
    session_id: str,
    screening_session_token: str | None = Header(default=None),
) -> dict[str, Any]:
    if not screening_session_token:
        raise HTTPException(status_code=401, detail="screening_session_token_required")
    try:
        return _workflow().decline_session(session_id=session_id, owner_token=screening_session_token)
    except ScreeningWorkflowError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc
