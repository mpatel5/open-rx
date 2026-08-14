"""Governed screening session workflow orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot
from backend.services.knowledge.sources.pathways.evaluator import PathwayEvaluator
from backend.services.knowledge.sources.pathways.registry import _pathway_from_dict
from backend.services.knowledge.sources.screening.eligibility import assess_instrument_availability
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.instrument_loader import (
    load_governed_instrument,
    load_governed_instrument_record,
)
from backend.services.knowledge.sources.screening.session_store import ScreeningSessionStore, _utcnow


class ScreeningWorkflowError(Exception):
    def __init__(self, code: str, *, status_code: int = 400):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def _public_declined(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "session_id": payload.get("session_id"),
        "instrument_id": payload.get("instrument_id"),
        "instrument_version": payload.get("instrument_version"),
        "snapshot_id": payload.get("snapshot_id"),
        "status": "declined",
        "started_at": payload.get("started_at"),
        "completed_at": payload.get("completed_at"),
        "completion_source": payload.get("completion_source"),
        "patient_id": payload.get("patient_id"),
        "guest_session_id": payload.get("guest_session_id"),
        "clinician_review_id": payload.get("clinician_review_id"),
        "score_result": None,
    }


@dataclass
class ScreeningWorkflow:
    store: ScreeningSessionStore | None = None
    engine: ScreeningEngine | None = None
    registry_root: Path | None = None

    def __post_init__(self) -> None:
        self.store = self.store or ScreeningSessionStore()
        self.engine = self.engine or ScreeningEngine()

    def availability(
        self,
        instrument_id: str,
        *,
        snapshot: KnowledgeSnapshot | None = None,
    ) -> dict[str, Any]:
        snapshot = snapshot or active_knowledge_snapshot()
        record = load_governed_instrument_record(
            instrument_id,
            snapshot=snapshot,
            registry_root=self.registry_root,
        )
        if record is None:
            return {
                "instrument_id": instrument_id,
                "available": False,
                "optional_screening_available": False,
                "status": "unavailable",
                "blockers": ["instrument_not_found"],
            }
        availability = assess_instrument_availability(record, snapshot=snapshot)
        presentation = dict(record.get("presentation") or {})
        availability["presentation"] = presentation
        availability["official_source_url"] = (
            (record.get("governance") or {}).get("official_source_url")
            or record.get("official_source_url")
        )
        return availability

    def start_session(
        self,
        *,
        instrument_id: str,
        patient_id: str | None = None,
        guest_session_id: str | None = None,
        clinician_review_id: str | None = None,
        consent_or_acknowledgment: bool = False,
        snapshot: KnowledgeSnapshot | None = None,
        patient_facts: dict[str, Any] | None = None,
        offer_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        snapshot = snapshot or active_knowledge_snapshot()
        record = load_governed_instrument_record(
            instrument_id,
            snapshot=snapshot,
            registry_root=self.registry_root,
        )
        if record is None:
            raise ScreeningWorkflowError("instrument_not_found", status_code=404)
        availability = assess_instrument_availability(record, snapshot=snapshot)
        if not availability["available"]:
            raise ScreeningWorkflowError("instrument_unavailable", status_code=403)

        instrument = load_governed_instrument(
            instrument_id,
            snapshot=snapshot,
            registry_root=self.registry_root,
        )
        if instrument is None:
            raise ScreeningWorkflowError("instrument_not_found", status_code=404)

        facts = dict(patient_facts or {})
        session, owner_token = self.store.create_session(
            instrument_id=instrument.instrument_id,
            instrument_version=instrument.version,
            snapshot_id=snapshot.snapshot_id if snapshot else None,
            instrument_snapshot=instrument.to_dict(),
            patient_id=patient_id,
            guest_session_id=guest_session_id,
            clinician_review_id=clinician_review_id,
            consent_or_acknowledgment=consent_or_acknowledgment,
            patient_facts=facts,
            offer_context=offer_context or {},
        )
        next_payload = self.engine.next_items(
            instrument=instrument,
            responses={},
            patient_facts=facts,
        )
        current_ref = next_payload["items"][0]["question_id"] if next_payload["items"] else None
        self.store.update_session(
            session["session_id"],
            owner_token=owner_token,
            current_question_ref=current_ref,
        )
        return {
            "session": session,
            "owner_token": owner_token,
            "instrument": self._instrument_metadata(instrument),
            "next": next_payload,
        }

    def decline_offer(
        self,
        *,
        instrument_id: str,
        patient_id: str | None = None,
        guest_session_id: str | None = None,
        clinician_review_id: str | None = None,
        snapshot: KnowledgeSnapshot | None = None,
    ) -> dict[str, Any]:
        """Persist offer-card decline for the current review/guest context."""
        snapshot = snapshot or active_knowledge_snapshot()
        instrument = load_governed_instrument(
            instrument_id,
            snapshot=snapshot,
            registry_root=self.registry_root,
        )
        if instrument is None:
            raise ScreeningWorkflowError("instrument_not_found", status_code=404)

        existing = self.store.find_active_decline(
            instrument_id=instrument.instrument_id,
            clinician_review_id=clinician_review_id,
            guest_session_id=guest_session_id,
            patient_id=patient_id,
        )
        if existing is not None:
            return {
                "session": _public_declined(existing),
                "screening_result": None,
                "clinician_status_label": "Screening declined — no result.",
                "adverse_flag": False,
            }

        session, _owner = self.store.create_declined_offer(
            instrument_id=instrument.instrument_id,
            instrument_version=instrument.version,
            snapshot_id=snapshot.snapshot_id if snapshot else None,
            instrument_snapshot=instrument.to_dict(),
            patient_id=patient_id,
            guest_session_id=guest_session_id,
            clinician_review_id=clinician_review_id,
            offer_context={"offer_policy": "hybrid"},
        )
        return {
            "session": session,
            "screening_result": None,
            "clinician_status_label": "Screening declined — no result.",
            "adverse_flag": False,
        }

    def clinician_offer(
        self,
        *,
        instrument_id: str,
        offer_kind: str = "initial_offer",
        patient_id: str | None = None,
        guest_session_id: str | None = None,
        clinician_review_id: str | None = None,
        actor: dict[str, Any] | None = None,
        snapshot: KnowledgeSnapshot | None = None,
    ) -> dict[str, Any]:
        """Record clinician initial offer or re-offer without scoring or diagnosis."""
        if offer_kind not in {"initial_offer", "reoffer"}:
            raise ScreeningWorkflowError("invalid_offer_kind")
        snapshot = snapshot or active_knowledge_snapshot()
        instrument = load_governed_instrument(
            instrument_id,
            snapshot=snapshot,
            registry_root=self.registry_root,
        )
        if instrument is None:
            raise ScreeningWorkflowError("instrument_not_found", status_code=404)
        session, owner_token = self.store.record_clinician_offer(
            instrument_id=instrument.instrument_id,
            instrument_version=instrument.version,
            snapshot_id=snapshot.snapshot_id if snapshot else None,
            instrument_snapshot=instrument.to_dict(),
            patient_id=patient_id,
            guest_session_id=guest_session_id,
            clinician_review_id=clinician_review_id,
            offer_kind=offer_kind,
            actor=actor or {},
        )
        return {
            "session": session,
            "owner_token": owner_token,
            "offer_kind": offer_kind,
            "screening_result": None,
            "medication_data_creates_taps_score": False,
            "offer_context": session.get("offer_context") or {},
        }

    def submit_response(
        self,
        *,
        session_id: str,
        owner_token: str,
        question_id: str,
        response: Any,
    ) -> dict[str, Any]:
        session = self.store.get_session_internal(session_id)
        if session is None:
            raise ScreeningWorkflowError("session_not_found", status_code=404)
        if session.get("status") != "in_progress":
            raise ScreeningWorkflowError("session_not_in_progress", status_code=409)

        instrument = self._load_pinned_instrument(session)
        patient_facts = dict(session.get("patient_facts") or {})
        responses = dict(session.get("responses") or {})
        responses[str(question_id)] = response
        next_payload = self.engine.next_items(
            instrument=instrument,
            responses=responses,
            patient_facts=patient_facts,
        )
        branching_history = self.engine._branching_history(instrument, responses)
        current_ref = next_payload["items"][0]["question_id"] if next_payload["items"] else None
        updated = self.store.update_session(
            session_id,
            owner_token=owner_token,
            responses=responses,
            branching_history=branching_history,
            current_question_ref=current_ref,
        )
        if updated is None:
            raise ScreeningWorkflowError("session_unauthorized", status_code=403)
        return {
            "session": updated,
            "next": next_payload,
        }

    def complete_session(
        self,
        *,
        session_id: str,
        owner_token: str,
        final_confirmation: bool,
    ) -> dict[str, Any]:
        if not final_confirmation:
            raise ScreeningWorkflowError("final_confirmation_required")
        session = self.store.get_session_internal(session_id)
        if session is None:
            raise ScreeningWorkflowError("session_not_found", status_code=404)
        if session.get("status") != "in_progress":
            raise ScreeningWorkflowError("session_not_in_progress", status_code=409)

        instrument = self._load_pinned_instrument(session)
        patient_facts = dict(session.get("patient_facts") or {})
        responses = dict(session.get("responses") or {})
        next_payload = self.engine.next_items(
            instrument=instrument,
            responses=responses,
            patient_facts=patient_facts,
        )
        if not next_payload["complete"]:
            raise ScreeningWorkflowError("session_incomplete")

        evaluation = self.engine.evaluate(
            instrument=instrument,
            responses=responses,
            patient_facts=patient_facts,
        )
        interpretation = evaluation.get("interpretation") or {}
        interpretation_refs = [str(interpretation.get("band_id"))] if interpretation.get("band_id") else []
        screening_result = self._serialize_screening_result(
            instrument=instrument,
            session=session,
            evaluation=evaluation,
        )
        pathway = self._evaluate_pathway_if_available(session, evaluation)
        updated = self.store.update_session(
            session_id,
            owner_token=owner_token,
            status="completed",
            completed_at=_utcnow(),
            completion_source="patient_in_app",
            score_result=evaluation,
            interpretation_refs=interpretation_refs,
            branching_history=evaluation.get("branching_history") or [],
        )
        if updated is None:
            raise ScreeningWorkflowError("session_unauthorized", status_code=403)
        return {
            "session": updated,
            "screening_result": screening_result,
            "pathway": pathway,
        }

    def decline_session(self, *, session_id: str, owner_token: str) -> dict[str, Any]:
        updated = self.store.update_session(
            session_id,
            owner_token=owner_token,
            status="declined",
            completed_at=_utcnow(),
            completion_source="patient_declined",
            score_result=None,
        )
        if updated is None:
            raise ScreeningWorkflowError("session_unauthorized", status_code=403)
        return {
            "session": updated,
            "screening_result": None,
            "clinician_status_label": "Screening declined — no result.",
            "adverse_flag": False,
        }

    def _load_pinned_instrument(self, session: dict[str, Any]):
        snapshot_payload = session.get("instrument_snapshot") or {}
        if snapshot_payload:
            from backend.services.knowledge.sources.screening.registry import _instrument_from_dict

            instrument = _instrument_from_dict(snapshot_payload)
            if instrument.version != session.get("instrument_version"):
                raise ScreeningWorkflowError("instrument_version_mismatch", status_code=409)
            return instrument

        snapshot_id = session.get("snapshot_id")
        snapshot = None
        if snapshot_id:
            from backend.services.knowledge.snapshot import _load_snapshot

            snapshot = _load_snapshot(str(snapshot_id))
        instrument = load_governed_instrument(
            str(session.get("instrument_id") or ""),
            snapshot=snapshot,
            registry_root=self.registry_root,
        )
        if instrument is None:
            raise ScreeningWorkflowError("instrument_not_found", status_code=404)
        if instrument.version != session.get("instrument_version"):
            raise ScreeningWorkflowError("instrument_version_mismatch", status_code=409)
        return instrument

    def _instrument_metadata(self, instrument) -> dict[str, Any]:
        presentation = dict(instrument.presentation or {})
        return {
            "instrument_id": instrument.instrument_id,
            "instrument_version": instrument.version,
            "title": instrument.title,
            "presentation": presentation,
            "official_source_url": instrument.official_source_url,
            "stages": list(instrument.stages or []),
        }

    def _serialize_screening_result(
        self,
        *,
        instrument,
        session: dict[str, Any],
        evaluation: dict[str, Any],
    ) -> dict[str, Any]:
        presentation = dict(instrument.presentation or {})
        patient_presentation = dict(presentation.get("patient") or {})
        interpretation = evaluation.get("interpretation") or {}
        return {
            "result_type": "screening_result",
            "display_as_diagnosis": False,
            "requires_clinical_interpretation": True,
            "instrument_id": instrument.instrument_id,
            "instrument_version": instrument.version,
            "snapshot_id": session.get("snapshot_id"),
            "session_id": session.get("session_id"),
            "completed_at": session.get("completed_at"),
            "source_defined_result": interpretation.get("label"),
            "recommended_next_step": patient_presentation.get("result_next_step")
            or patient_presentation.get("next_step"),
            "view_details_label": patient_presentation.get("result_view_details_label"),
            "discuss_with_clinician_label": patient_presentation.get("result_discuss_label"),
            "patient_title": patient_presentation.get("result_title")
            or patient_presentation.get("completed_title")
            or "Screening completed",
            "disclaimer": patient_presentation.get("disclaimer")
            or "This screening is not a diagnosis.",
            "show_numeric_score": bool(patient_presentation.get("show_numeric_score")),
            "score": evaluation.get("score") if patient_presentation.get("show_numeric_score") else None,
            "interpretation": interpretation,
            "source_provenance": {
                "official_source_url": instrument.official_source_url,
                "source_refs": list(instrument.source_refs or []),
            },
        }

    def _evaluate_pathway_if_available(
        self,
        session: dict[str, Any],
        evaluation: dict[str, Any],
    ) -> dict[str, Any] | None:
        snapshot_id = session.get("snapshot_id")
        if not snapshot_id:
            return None
        from backend.services.knowledge.snapshot import _load_snapshot

        snapshot = _load_snapshot(str(snapshot_id))
        if snapshot is None:
            return None
        pathways = getattr(snapshot, "intervention_pathways", ()) or ()
        if not pathways:
            return None
        pathway_record = dict(pathways[0])
        if not pathway_record.get("active"):
            return {
                "pathway_id": pathway_record.get("pathway_id"),
                "eligible": False,
                "executable": False,
                "status": "inactive",
            }
        pathway = _pathway_from_dict(pathway_record)
        score = evaluation.get("score")
        score_value = score if isinstance(score, int) else sum(score.values()) if isinstance(score, dict) else 0
        result = PathwayEvaluator().evaluate(
            pathway=pathway,
            context={"screening_score": score_value},
            patient_facts={"calculator": [{"code": "screening_score", "value": score_value}]},
        )
        return {
            "pathway_id": pathway.pathway_id,
            "eligible": bool(result.get("eligible")),
            "executable": False,
            "status": "clinician_review_required",
            "suggested_steps": result.get("steps") or [],
        }
