"""FastAPI routes for governed optional screening workflows."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.services.identity.patient_auth import validate_session as validate_patient_session
from backend.services.knowledge.sources.screening.workflow import ScreeningWorkflow, ScreeningWorkflowError

router = APIRouter(prefix="/api/screening", tags=["screening"])


class ScreeningSessionStartRequest(BaseModel):
    instrument_id: str
    guest_session_id: str | None = None
    clinician_review_id: str | None = None
    consent_or_acknowledgment: bool = False


class ScreeningResponseRequest(BaseModel):
    question_id: str
    response: Any


class ScreeningCompleteRequest(BaseModel):
    final_confirmation: bool = False


def _workflow() -> ScreeningWorkflow:
    return ScreeningWorkflow()


def _patient_id_from_auth(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        return None
    try:
        patient = validate_patient_session(token)
    except Exception:
        return None
    if not patient:
        return None
    return str(patient.get("id") or patient.get("patient_id") or "")


def _owner_token_header(screening_session_token: str | None = Header(default=None)) -> str | None:
    return screening_session_token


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
    workflow = _workflow()
    session = workflow.store.get_session(
        session_id,
        owner_token=screening_session_token,
        patient_id=patient_id,
        include_responses=True,
    )
    if session is None:
        raise HTTPException(status_code=404, detail="session_not_found")
    payload: dict[str, Any] = {"session": session}
    if session.get("status") == "in_progress":
        internal = workflow.store.get_session_internal(session_id)
        if internal is not None:
            instrument = workflow._load_pinned_instrument(internal)
            payload["next"] = workflow.engine.next_items(
                instrument=instrument,
                responses=internal.get("responses") or {},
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
