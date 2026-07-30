"""Central recommendation registry — rich REC objects with IDs, priority, and dependencies."""

from __future__ import annotations

import re

from datetime import date

from backend.services.reports.action_dashboard import _normalize_token, _urgency_for_row
from backend.services.reports.evidence_objects import build_evidence_objects
from backend.services.reports.evidence_provenance import (
    build_confidence_patient_context,
    compute_recommendation_confidence,
)
from backend.services.reports.intervention_confidence import (
    _catalog_confidence_for_med,
    _catalog_pair_confidence,
    _regimen_row_confidence,
)
from backend.services.reports.shared_decision_making import (
    _RECOMMENDATION_PROFILES,
    _profile_for_change,
)
from backend.services.reports.recommendation_lifecycle import finalize_recommendation

_PRIORITY_ORDER = ("Critical", "High", "Medium", "Low")
_URGENCY_TO_TIMELINE = {
    "Immediate": "day0",
    "Soon": "week1",
    "Routine": "week1",
    "Monitor": "month3",
    "Later": "month3",
}

_GENERIC_PROFILES: dict[str, dict] = {
    "metformin": {
        "expected_benefit": "Reduce lactic acidosis risk in CKD",
        "risk_if_ignored": "Continued full-dose metformin with reduced renal clearance",
        "monitoring": ["Repeat eGFR in 3 months", "HbA1c follow-up"],
        "priority": "High",
    },
    "spironolactone": {
        "expected_benefit": "Reduce hyperkalemia risk",
        "risk_if_ignored": "Persistent hyperkalemia with dual RAAS blockade",
        "monitoring": ["Repeat potassium in 3–7 days", "Repeat BMP in 2–4 weeks"],
        "priority": "Critical",
    },
    "allopurinol": {
        "expected_benefit": "Safer urate lowering in CKD",
        "risk_if_ignored": "Dose-related toxicity at standard allopurinol dose",
        "monitoring": ["Serum urate in 3 months"],
        "priority": "Medium",
    },
    "aspirin": {
        "expected_benefit": "Avoid unnecessary dual antithrombotic therapy",
        "risk_if_ignored": "Continued bleeding risk without clear indication",
        "monitoring": ["Document indication in chart"],
        "priority": "High",
    },
    "empagliflozin": {
        "expected_benefit": "Cardiorenal protection in diabetic kidney disease",
        "risk_if_ignored": "Missed guideline-directed kidney and heart protection",
        "monitoring": ["eGFR and blood pressure before start", "Volume status at 2–4 weeks"],
        "priority": "High",
    },
}

_CONTINUE_THERAPY_PROFILES: dict[str, dict] = {
    "atorvastatin": {
        "summary": "No major optimization needed. Continue therapy.",
        "monitoring": ["Lipid panel in 4–12 weeks"],
        "priority": "Low",
    },
    "lisinopril": {
        "summary": "Continue therapy.",
        "monitoring": ["Potassium and creatinine every 3–6 months (CKD)"],
        "priority": "Low",
    },
    "warfarin": {
        "reason": "Stroke prevention for atrial fibrillation",
        "monitoring": ["INR every 4 weeks per anticoagulation protocol"],
    },
    "amlodipine": {
        "summary": "Continue therapy.",
        "monitoring": ["Blood pressure at routine visits"],
        "priority": "Low",
    },
    "omeprazole": {
        "summary": "Continue therapy.",
        "monitoring": ["Reassess long-term PPI need periodically"],
        "priority": "Low",
    },
    "tiotropium": {
        "summary": "Continue therapy.",
        "monitoring": ["COPD symptoms and inhaler technique at routine visits"],
        "priority": "Low",
    },
}

_MONITORING_FOLLOWUPS: list[dict] = [
    {
        "trigger_med": "ibuprofen",
        "trigger_actions": {"stop", "replace"},
        "action_verb": "Monitor",
        "title": "Repeat INR",
        "reason": "NSAID removed while patient remains on warfarin",
        "expected_benefit": "Confirm anticoagulation stability after interaction removed",
        "timing": "3–7 days",
        "owner": "Anticoagulation clinic / Primary care",
        "priority": "High",
        "urgency": "Soon",
    },
    {
        "trigger_med": "ibuprofen",
        "trigger_actions": {"stop", "replace"},
        "action_verb": "Assess",
        "title": "Assess pain control",
        "reason": "NSAID discontinued — confirm analgesic plan",
        "expected_benefit": "Maintain function without reintroducing bleeding risk",
        "timing": "1–2 weeks",
        "owner": "Primary care",
        "priority": "Medium",
        "urgency": "Soon",
    },
    {
        "trigger_med": "simvastatin",
        "trigger_actions": {"stop"},
        "action_verb": "Monitor",
        "title": "Repeat lipid panel",
        "reason": "Duplicate statin stopped — confirm LDL on remaining statin",
        "expected_benefit": "Verify lipid control on single statin regimen",
        "timing": "8 weeks",
        "owner": "Primary care / Cardiology",
        "priority": "Medium",
        "urgency": "Routine",
        "timeline_bucket": "month3",
    },
    {
        "trigger_med": "spironolactone",
        "trigger_actions": {"temporarily hold", "hold", "reduce"},
        "action_verb": "Monitor",
        "title": "Repeat potassium",
        "reason": "RAAS agent changed while potassium elevated",
        "expected_benefit": "Confirm hyperkalemia resolving",
        "timing": "3–7 days",
        "owner": "Nephrology / Primary care",
        "priority": "Critical",
        "urgency": "Soon",
    },
    {
        "trigger_med": "empagliflozin",
        "trigger_actions": {"add"},
        "action_verb": "Monitor",
        "title": "Check renal function before SGLT2 start",
        "reason": "Guideline-directed SGLT2 initiation",
        "expected_benefit": "Safe initiation with appropriate eGFR",
        "timing": "Before start",
        "owner": "Endocrinology / Primary care",
        "priority": "High",
        "urgency": "Soon",
    },
]


def _rec_id(index: int) -> str:
    return f"REC-{index:03d}"


def _title_case_med(name: str | None) -> str:
    token = (name or "").strip()
    return token[:1].upper() + token[1:] if token else "Medication"


def _action_verb(action: str | None) -> str:
    mapping = {
        "stop": "STOP",
        "replace": "STOP",
        "deprescribe": "STOP",
        "switch": "SWITCH",
        "temporarily hold": "HOLD",
        "hold": "HOLD",
        "reduce": "REDUCE",
        "adjust": "REDUCE",
        "add": "ADD",
        "review": "REVIEW",
        "confirm indication": "REVIEW",
        "confirm": "REVIEW",
        "monitor": "MONITOR",
        "assess": "ASSESS",
    }
    return mapping.get((action or "").lower(), (action or "REVIEW").upper())


def _infer_priority(
    *,
    action: str,
    reason: str,
    profile: dict | None,
    generic: str,
    severity_group: str | None = None,
) -> str:
    if profile and profile.get("priority"):
        return profile["priority"]
    generic_profile = _GENERIC_PROFILES.get(generic) or {}
    if generic_profile.get("priority"):
        return generic_profile["priority"]
    action_l = (action or "").lower()
    reason_l = (reason or "").lower()
    if severity_group == "Critical" or "hyperkalemia" in reason_l:
        return "Critical"
    if generic == "spironolactone" and action_l in {"temporarily hold", "hold"}:
        return "Critical"
    if action_l in {"stop", "replace", "deprescribe"} and (
        "bleeding" in reason_l or "duplicate" in reason_l or generic in {"ibuprofen", "simvastatin"}
    ):
        return "High"
    if action_l in {"reduce", "add", "switch"}:
        return "High"
    if action_l in {"review", "confirm indication", "confirm"}:
        # A review forced by conflicting critical labs guards a potential
        # stop/reduce — it must not sink to routine priority.
        if "conflicting" in reason_l and "verify" in reason_l:
            return "High"
        return "Medium"
    if action_l in {"monitor", "assess"}:
        return profile.get("priority") if profile else "Medium"
    return "Medium"


def _priority_rank(priority: str) -> int:
    try:
        return _PRIORITY_ORDER.index(priority)
    except ValueError:
        return len(_PRIORITY_ORDER)


def _confidence_for_row(
    row: dict,
    *,
    catalog: dict | None,
    patient: dict | None,
    evidence_basis: list[dict],
) -> dict:
    confidence, _ = _regimen_row_confidence(row, catalog=catalog, patient=patient)
    if confidence:
        return confidence
    patient_ctx = build_confidence_patient_context(
        patient,
        finding_type="guideline",
        recommendation=row.get("reason"),
    )
    return compute_recommendation_confidence(evidence_basis, patient_context=patient_ctx)


def _history_for_change(
    *,
    medication: str,
    action: str,
    current_dose: str | None = None,
    target_dose: str | None = None,
    alternative: str | None = None,
) -> list[dict]:
    current_summary = f"{medication} {current_dose}".strip() if current_dose else medication
    recommended_summary = f"{_action_verb(action)} {medication}".strip()
    if target_dose and action.lower() in {"reduce", "adjust"}:
        recommended_summary = f"Reduce {medication} to {target_dose}"
    history: list[dict] = [{"state": "current", "summary": current_summary}]
    history.append({"state": "recommended", "summary": recommended_summary})
    if alternative:
        history.append({"state": "accepted", "summary": alternative, "optional": True})
    history.append({"state": "completed", "summary": None, "optional": True})
    return history


def _build_medication_recommendation(
    row: dict,
    *,
    rec_index: int,
    catalog: dict | None,
    patient: dict | None,
    changes: list[dict],
) -> dict:
    medication = row.get("medication") or "Medication"
    generic = _normalize_token(medication)
    action = row.get("action") or "Review"
    reason = row.get("reason") or ""

    change = next(
        (
            item for item in changes
            if _normalize_token(item.get("medication")) == generic
        ),
        {"medication": medication, "action": action.lower(), "rationale": reason},
    )
    profile = _profile_for_change(change) or {}
    generic_profile = _GENERIC_PROFILES.get(generic) or {}

    evidence_basis = list(profile.get("evidence_basis") or [])
    if not evidence_basis and row.get("evidence_tier"):
        evidence_basis = [{
            "source": row.get("evidence") or row.get("evidence_tier"),
            "source_type": "guideline" if "guideline" in str(row.get("evidence_tier")).lower() else "label",
        }]

    catalog_conf, _ = _catalog_confidence_for_med(catalog, generic)
    pair_conf = _catalog_pair_confidence(catalog, generic, "warfarin")
    confidence = pair_conf or catalog_conf or _confidence_for_row(
        row, catalog=catalog, patient=patient, evidence_basis=evidence_basis,
    )

    alternatives = profile.get("alternatives") or []
    if change.get("replacement"):
        alternatives = [change["replacement"], *alternatives]
    alternative = alternatives[0] if alternatives else None

    benefits = profile.get("benefits") or []
    risks_ignored = profile.get("risks") or []
    monitoring = list(profile.get("decision_points") or generic_profile.get("monitoring") or [])

    return {
        "id": _rec_id(rec_index),
        "type": "medication_change",
        "title": profile.get("title") or f"{_action_verb(action)} {medication}",
        "medication": medication,
        "medication_token": generic,
        "action": {
            "verb": _action_verb(action),
            "medication": medication,
            "display": f"{_action_verb(action)} {medication}",
        },
        "priority": _infer_priority(
            action=action,
            reason=reason,
            profile={**generic_profile, **profile},
            generic=generic,
        ),
        "urgency": _urgency_for_row(row, catalog),
        "reason": profile.get("rationale") or reason,
        "expected_benefit": benefits[0] if benefits else generic_profile.get("expected_benefit"),
        "expected_benefits": benefits or (
            [generic_profile["expected_benefit"]] if generic_profile.get("expected_benefit") else []
        ),
        "risk_if_ignored": risks_ignored[0] if risks_ignored else generic_profile.get("risk_if_ignored"),
        "risks_if_ignored": risks_ignored,
        "alternative": alternative,
        "alternatives": alternatives,
        "monitoring": monitoring,
        "confidence": confidence,
        "evidence": build_evidence_objects(evidence_basis),
        "depends_on": [],
        "enables": [],
        "follow_up_tasks": [],
        "outcome": None,
        "completed_by": None,
        "completed_date": None,
        "assigned_to": "Primary care",
        "created_date": None,
        "due_date": None,
        "status": "open",
        "task_status": "open",
        "history": _history_for_change(
            medication=medication,
            action=action,
            current_dose=row.get("current_dose"),
            target_dose=row.get("target_dose"),
            alternative=alternative,
        ),
        "timeline_bucket": _URGENCY_TO_TIMELINE.get(_urgency_for_row(row, catalog), "week1"),
    }


def _build_monitoring_recommendation(
    template: dict,
    *,
    rec_index: int,
    parent_id: str,
    parent_med: str,
) -> dict:
    action_verb = template.get("action_verb") or "Monitor"
    title = template.get("title") or "Monitoring"
    urgency = template.get("urgency") or "Soon"
    timeline_bucket = template.get("timeline_bucket") or _URGENCY_TO_TIMELINE.get(urgency, "week1")

    return {
        "id": _rec_id(rec_index),
        "type": "monitoring",
        "title": title,
        "medication": parent_med,
        "medication_token": template.get("trigger_med"),
        "action": {
            "verb": action_verb.upper(),
            "medication": title,
            "display": title,
        },
        "priority": template.get("priority") or "Medium",
        "urgency": urgency if isinstance(urgency, str) and urgency[0].isupper() else "Soon",
        "reason": template.get("reason") or "",
        "expected_benefit": template.get("expected_benefit"),
        "risk_if_ignored": "Missed safety monitoring after regimen change",
        "alternative": None,
        "alternatives": [],
        "monitoring": [template.get("timing") or "As clinically indicated"],
        "timeline": template.get("timing") or "As clinically indicated",
        "owner": template.get("owner") or "Primary care",
        "confidence": {"percent": 85, "label": "High"},
        "evidence": build_evidence_objects([{
            "source": "Clinical monitoring standard",
            "source_type": "monitoring_standard",
        }]),
        "depends_on": [parent_id],
        "enables": [],
        "follow_up_tasks": [],
        "outcome": None,
        "completed_by": None,
        "completed_date": None,
        "assigned_to": template.get("owner") or "Primary care",
        "created_date": None,
        "due_date": None,
        "status": "open",
        "task_status": "open",
        "history": [
            {"state": "current", "summary": "Not yet ordered"},
            {"state": "recommended", "summary": title},
            {"state": "completed", "summary": None, "optional": True},
        ],
        "timeline_bucket": timeline_bucket,
    }


def _build_medication_status_entry(
    row: dict,
    *,
    visit_date: str | None = None,
) -> dict:
    """Stable therapy — medication status, not an actionable REC."""
    medication = row.get("medication") or "Medication"
    generic = _normalize_token(medication)
    profile = _CONTINUE_THERAPY_PROFILES.get(generic) or {}
    reason = row.get("reason") or profile.get("reason") or profile.get("summary") or "Continue current therapy"
    from backend.services.reports.medication_disposition import build_optimization_review

    return {
        "medication": medication,
        "medication_token": generic,
        "status": "Continue",
        "reason": reason,
        "optimization_review": build_optimization_review(row, status_entry={"monitoring": profile.get("monitoring")}),
        "monitoring": list(profile.get("monitoring") or []),
        "last_reviewed": (visit_date or date.today().isoformat())[:10],
    }


def _wire_dependencies(recommendations: list[dict]) -> None:
    by_id = {item["id"]: item for item in recommendations}
    for item in recommendations:
        for parent_id in item.get("depends_on") or []:
            parent = by_id.get(parent_id)
            if parent is not None:
                enables = parent.setdefault("enables", [])
                if item["id"] not in enables:
                    enables.append(item["id"])


def _trigger_matches_parent(parent: dict, template: dict) -> bool:
    verbs = {str(v).lower() for v in (template.get("trigger_actions") or set())}
    parent_verb = (parent.get("action") or {}).get("verb", "").lower()
    if parent_verb in verbs:
        return True
    if parent_verb == "stop" and verbs & {"replace", "deprescribe", "switch"}:
        return True
    if parent_verb == "hold" and "temporarily hold" in verbs:
        return True
    return False


def build_recommendation_registry(
    *,
    recommended_regimen: dict | None = None,
    interaction_catalog: dict | None = None,
    patient: dict | None = None,
    monitoring_care_plan: dict | None = None,
    prior_registry: dict | None = None,
    visit_date: str | None = None,
) -> dict:
    """Build canonical REC-### objects for all regimen and monitoring actions."""
    from backend.services.reports.recommendation_lifecycle import (
        build_task_management,
        merge_prior_registry,
    )

    plan = (recommended_regimen or {}).get("regimen_plan") or []
    changes = (recommended_regimen or {}).get("changes") or []
    recommendations: list[dict] = []
    medication_status: list[dict] = []
    med_rec_by_token: dict[str, str] = {}
    continue_rows: list[dict] = []
    rec_index = 1

    for row in plan:
        action = (row.get("action") or "").lower()
        if action in {"continue"}:
            continue_rows.append(row)
            continue
        raw = _build_medication_recommendation(
            row,
            rec_index=rec_index,
            catalog=interaction_catalog,
            patient=patient,
            changes=changes,
        )
        rec = finalize_recommendation(raw, visit_date=visit_date)
        recommendations.append(rec)
        med_rec_by_token[rec["medication_token"]] = rec["id"]
        rec_index += 1

    inr_documented = ((patient or {}).get("labs") or {}).get("inr") is not None
    for template in _MONITORING_FOLLOWUPS:
        trigger = template.get("trigger_med")
        parent_id = med_rec_by_token.get(trigger or "")
        if not parent_id:
            continue
        parent = next((item for item in recommendations if item["id"] == parent_id), None)
        if not parent:
            continue
        if not _trigger_matches_parent(parent, template):
            continue
        if template.get("title") == "Repeat INR" and not inr_documented:
            template = {
                **template,
                "title": "Obtain baseline INR",
                "reason": "No prior INR on file — current anticoagulation control cannot be assessed",
            }
        mon_rec = _build_monitoring_recommendation(
            template,
            rec_index=rec_index,
            parent_id=parent_id,
            parent_med=parent.get("medication") or _title_case_med(trigger),
        )
        recommendations.append(finalize_recommendation(mon_rec, visit_date=visit_date))
        rec_index += 1

    for row in continue_rows:
        medication_status.append(
            _build_medication_status_entry(row, visit_date=visit_date),
        )

    _wire_dependencies(recommendations)
    for index, rec in enumerate(recommendations):
        recommendations[index] = finalize_recommendation(rec, visit_date=visit_date)
    recommendations.sort(key=lambda item: (_priority_rank(item.get("priority") or "Low"), item["id"]))

    registry = {
        "title": "Recommendation Registry",
        "recommendation_count": len(recommendations),
        "recommendations": recommendations,
        "medication_status": medication_status,
        "by_id": {item["id"]: item for item in recommendations if item.get("id")},
        "by_medication": dict(med_rec_by_token),
        "visit_date": (visit_date or "")[:10] or None,
    }
    if prior_registry:
        registry = merge_prior_registry(registry, prior_registry, visit_date=visit_date)
    registry["task_management"] = build_task_management(registry)
    return registry


def format_recommendation_block(rec: dict) -> list[str]:
    """Rich text block for a single recommendation."""
    if not rec:
        return []
    lines = [
        f"{rec.get('id')} — {rec.get('title')}",
        "-" * max(20, len(rec.get("title") or "")),
        f"Action: {rec.get('action', {}).get('display') or rec.get('title')}",
        f"Priority: {rec.get('priority') or 'Medium'}",
        f"Urgency: {rec.get('urgency') or 'Routine'}",
    ]
    if rec.get("reason"):
        lines.append(f"Reason: {rec['reason']}")
    if rec.get("expected_benefit"):
        lines.append(f"Expected benefit: {rec['expected_benefit']}")
    if rec.get("risk_if_ignored"):
        lines.append(f"Risk if ignored: {rec['risk_if_ignored']}")
    if rec.get("alternative"):
        lines.append(f"Alternative: {rec['alternative']}")
    monitoring = rec.get("monitoring") or []
    if monitoring:
        lines.append(f"Monitoring: {monitoring[0]}")
        for item in monitoring[1:3]:
            lines.append(f"  • {item}")
    depends = rec.get("depends_on") or []
    if depends:
        lines.append(f"Depends on: {', '.join(depends)}")
    enables = rec.get("enables") or []
    if enables:
        lines.append(f"Enables: {', '.join(enables)}")
    lines.append("")
    return lines
