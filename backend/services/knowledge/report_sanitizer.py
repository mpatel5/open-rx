"""Zero clinical outputs when governed mode lacks active knowledge or policy snapshots."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.policy_loader import active_clinical_policy_snapshot
from backend.services.knowledge.snapshot import active_knowledge_snapshot, require_governed_knowledge


def _empty_registry() -> dict[str, Any]:
    return {"recommendations": [], "medication_dispositions": []}


def _empty_executive_summary() -> dict[str, Any]:
    return {
        "optimization_score": None,
        "optimization_score_display": None,
        "score_category": None,
        "score_tiers": [],
        "immediate_actions": [],
        "urgent_findings": 0,
        "optimization_opportunities": 0,
    }


def apply_governed_clinical_policy(report: dict[str, Any]) -> dict[str, Any]:
    """
    Enforce invariant 8 on assembled clinical report payloads.

    When ``OPENRX_REQUIRE_GOVERNED_KNOWLEDGE`` is set, clinical findings require
    both an active knowledge snapshot and an active clinical-policy snapshot.
  """
    if not require_governed_knowledge():
        policy = active_clinical_policy_snapshot()
        if policy is not None:
            report["policy_snapshot_id"] = policy.policy_snapshot_id
            report["policy_snapshot_hash"] = policy.hash
        return report

    knowledge = active_knowledge_snapshot()
    policy = active_clinical_policy_snapshot()
    if knowledge is not None and policy is not None:
        report["knowledge_snapshot_id"] = knowledge.snapshot_id
        report["knowledge_snapshot_hash"] = knowledge.hash
        report["policy_snapshot_id"] = policy.policy_snapshot_id
        report["policy_snapshot_hash"] = policy.hash
        return report

    report["findings_catalog"] = {}
    report["ranked_findings"] = []
    report["recommendation_registry"] = _empty_registry()
    report["executive_summary"] = _empty_executive_summary()
    report["medication_optimization_plan"] = {}
    report["action_dashboard"] = {}
    report["monitoring_care_plan"] = {}
    report["expected_clinical_outcomes"] = {}
    report["shared_decision_making_report"] = {}
    for key in (
        "interaction_report",
        "duplicate_therapy_report",
        "allergy_report",
        "contraindication_report",
        "lactation_report",
        "pregnancy_report",
        "pregnancy_dose_report",
        "deprescribing_report",
        "geriatric_safety_report",
        "substance_related_risk_report",
        "guideline_report",
        "safety_issue_report",
        "medication_safety_report",
    ):
        if key in report:
            report[key] = {"findings": []}
    for count_key in (
        "lactation_safety_count",
        "pregnancy_safety_count",
        "hepatic_dose_count",
        "deprescribing_finding_count",
        "geriatric_safety_finding_count",
        "substance_related_risk_finding_count",
        "guideline_optimizer_finding_count",
    ):
        report[count_key] = 0
    if knowledge is None and policy is None:
        report["governed_clinical_state"] = "no_active_knowledge_or_policy_snapshot"
    elif knowledge is None:
        report["governed_clinical_state"] = "no_active_knowledge_snapshot"
    else:
        report["governed_clinical_state"] = "no_active_policy_snapshot"
    return report
