"""Family #12 governed runtime slice — AF anticoagulation gap with catalog fallback."""

from __future__ import annotations

import os
from typing import Any

from backend.models.finding import Finding
from backend.services.findings.adapters import adapt_guideline_gap_report
from backend.services.findings.emitter import finding_to_legacy_dict
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.guideline_parity import (
    AF_ANTICOAGULATION_GAP_RULE_ID,
    AF_ANTICOAGULATION_GAP_SOURCE_CRITERION_ID,
    GUIDELINE_SLICE_CRITERION_ID,
    LEGACY_RULE_ID as HYPERKALEMIA_RAAS_TRIPLE_RULE_ID,
    _is_governed_af_anticoagulation_gap,
    _is_governed_hyperkalemia_raas_triple,
    compare_af_anticoagulation_gap_parity,
    compare_hyperkalemia_raas_triple_parity,
)
from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules

GOVERNED_AF_ENV = "OPENRX_GUIDELINE_GAPS_GOVERNED_AF"
GOVERNED_AF_PARITY_ENV = "OPENRX_GUIDELINE_GAPS_AF_PARITY"
GOVERNED_HYPERKALEMIA_SHADOW_ENV = "OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA"


def governed_af_runtime_enabled() -> bool:
    return os.environ.get(GOVERNED_AF_ENV, "").strip().lower() in {"1", "true", "yes"}


def governed_af_parity_enabled() -> bool:
    if governed_af_runtime_enabled():
        return True
    return os.environ.get(GOVERNED_AF_PARITY_ENV, "").strip().lower() in {"1", "true", "yes"}


def governed_hyperkalemia_shadow_enabled() -> bool:
    return os.environ.get(GOVERNED_HYPERKALEMIA_SHADOW_ENV, "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _gap_evaluable_hyperkalemia_criterion(raw: dict[str, Any]) -> bool:
    if raw.get("criterionType") != "guideline_optimization":
        return False
    if raw.get("automaticGapEvaluationEligible") is False:
        return False
    return str(raw.get("id") or "") == GUIDELINE_SLICE_CRITERION_ID


def active_governed_hyperkalemia_criterion(snapshot: KnowledgeSnapshot | None) -> dict[str, Any] | None:
    """Return the evaluable hyperkalemia bridge criterion, if present."""
    if snapshot is None:
        return None
    for raw in snapshot.criteria:
        if str(raw.get("id") or "") != GUIDELINE_SLICE_CRITERION_ID:
            continue
        if not _gap_evaluable_hyperkalemia_criterion(raw):
            continue
        return raw
    return None


def governed_hyperkalemia_runtime_available(snapshot: KnowledgeSnapshot | None = None) -> bool:
    snapshot = snapshot or active_knowledge_snapshot()
    return active_governed_hyperkalemia_criterion(snapshot) is not None


def _gap_evaluable_af_criterion(raw: dict[str, Any]) -> bool:
    if raw.get("criterionType") != "guideline_gap":
        return False
    if raw.get("automaticGapEvaluationEligible") is False:
        return False
    derivation = raw.get("evaluatorDerivation") or {}
    return derivation.get("derivationKind") == "recommended_therapy_absent"


def active_governed_af_criterion(snapshot: KnowledgeSnapshot | None) -> dict[str, Any] | None:
    """Return the evaluable source-extracted AF anticoagulation criterion, if present."""
    if snapshot is None:
        return None
    for raw in snapshot.criteria:
        criterion_id = str(raw.get("id") or "")
        if criterion_id != AF_ANTICOAGULATION_GAP_SOURCE_CRITERION_ID and not criterion_id.startswith(
            "crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_"
        ):
            continue
        if not _gap_evaluable_af_criterion(raw):
            continue
        return raw
    return None


def governed_af_runtime_available(snapshot: KnowledgeSnapshot | None = None) -> bool:
    snapshot = snapshot or active_knowledge_snapshot()
    return active_governed_af_criterion(snapshot) is not None


def _catalog_af_findings(
    *,
    medications: list[dict[str, Any]],
    patient: dict[str, Any] | None,
    conditions: list[str],
    active_route_ids: set[str],
    risk_calculators: dict[str, Any] | None,
    guideline_recommendations: dict[str, Any] | None,
    guideline_routes: list[dict[str, Any]] | None,
    guideline_evidence: list[dict[str, Any]] | None,
) -> list[Finding]:
    raw = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=active_route_ids,
        only_rule_ids={AF_ANTICOAGULATION_GAP_RULE_ID},
        risk_calculators=risk_calculators,
        guideline_recommendations=guideline_recommendations,
        guideline_routes=guideline_routes,
        guideline_evidence=guideline_evidence,
    )
    return adapt_guideline_gap_report({"findings": raw})


def evaluate_governed_af_guideline_gap_findings(
    *,
    patient: dict[str, Any] | None,
    medications: list[dict[str, Any]],
    snapshot: KnowledgeSnapshot | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> list[Finding]:
    snapshot = snapshot or active_knowledge_snapshot()
    if snapshot is None or active_governed_af_criterion(snapshot) is None:
        return []
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )
    return [item for item in findings if _is_governed_af_anticoagulation_gap(item)]


def _catalog_hyperkalemia_findings(
    *,
    medications: list[dict[str, Any]],
    patient: dict[str, Any] | None,
    conditions: list[str],
    active_route_ids: set[str],
    risk_calculators: dict[str, Any] | None,
    guideline_recommendations: dict[str, Any] | None,
    guideline_routes: list[dict[str, Any]] | None,
    guideline_evidence: list[dict[str, Any]] | None,
) -> list[Finding]:
    raw = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=active_route_ids,
        only_rule_ids={HYPERKALEMIA_RAAS_TRIPLE_RULE_ID},
        risk_calculators=risk_calculators,
        guideline_recommendations=guideline_recommendations,
        guideline_routes=guideline_routes,
        guideline_evidence=guideline_evidence,
    )
    return adapt_guideline_gap_report({"findings": raw})


def evaluate_governed_hyperkalemia_guideline_findings(
    *,
    patient: dict[str, Any] | None,
    medications: list[dict[str, Any]],
    snapshot: KnowledgeSnapshot | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> list[Finding]:
    snapshot = snapshot or active_knowledge_snapshot()
    if snapshot is None or active_governed_hyperkalemia_criterion(snapshot) is None:
        return []
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )
    return [item for item in findings if _is_governed_hyperkalemia_raas_triple(item)]


def governed_af_finding_to_catalog_entry(finding: Finding) -> dict[str, Any]:
    """Map governed AF finding into legacy optimizer report shape for Family #12."""
    enriched = Finding(
        category=finding.category,
        severity=finding.severity,
        recommendation=finding.recommendation,
        rationale=finding.rationale,
        evidence=finding.evidence,
        confidence=finding.confidence,
        medication=finding.medication,
        medications=finding.medications,
        rule_id=AF_ANTICOAGULATION_GAP_RULE_ID,
        engine="clinical_intelligence",
        match_type="governed_guideline_criterion",
        reference_url=finding.reference_url,
        headline=finding.headline,
        finding_id=finding.finding_id,
        legacy_finding_type="guideline_gap",
        extra={
            **(finding.extra or {}),
            "rule_type": "guideline_gap",
            "route_id": (finding.extra or {}).get("route_id") or "atrial_fibrillation",
            "evaluation_path": "governed_criteria",
            "structured_criterion_id": (finding.extra or {}).get("structured_criterion_id")
            or finding.finding_id,
        },
    )
    return finding_to_legacy_dict(
        enriched,
        legacy_fields={
            "rule_type": "guideline_gap",
            "route_id": "atrial_fibrillation",
            "guideline": "ACC/AHA Atrial Fibrillation Guideline",
        },
    )


def build_af_shadow_parity_report(
    *,
    catalog_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    return compare_af_anticoagulation_gap_parity(
        legacy_findings=catalog_findings,
        governed_findings=governed_findings,
    )


def build_hyperkalemia_shadow_parity_report(
    *,
    catalog_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    return compare_hyperkalemia_raas_triple_parity(
        legacy_findings=catalog_findings,
        governed_findings=governed_findings,
    )


def merge_governed_af_runtime_findings(
    *,
    catalog_findings: list[dict[str, Any]],
    governed_findings: list[Finding],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Replace catalog AF slice with governed findings when runtime is enabled."""
    governed_entries = [governed_af_finding_to_catalog_entry(item) for item in governed_findings]
    merged = [
        item
        for item in catalog_findings
        if str(item.get("rule_id") or "") != AF_ANTICOAGULATION_GAP_RULE_ID
    ]
    merged.extend(governed_entries)
    runtime_metadata = {
        "enabled": True,
        "slice": "guideline_af_anticoagulation_gap",
        "governed_runtime_enabled": True,
        "governed_finding_count": len(governed_entries),
        "catalog_af_suppressed": True,
        "authoritative_path": "governed_criteria",
        "criterion_id": AF_ANTICOAGULATION_GAP_SOURCE_CRITERION_ID,
        "legacy_rule_id": AF_ANTICOAGULATION_GAP_RULE_ID,
    }
    return merged, runtime_metadata


def build_hyperkalemia_shadow_runtime_metadata(
    *,
    catalog_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    """Shadow-only metadata — catalog findings remain authoritative."""
    return {
        "enabled": True,
        "slice": "guideline_hyperkalemia_raas_triple",
        "authoritative_path": "catalog",
        "governed_runtime_enabled": False,
        "governed_finding_count": len(governed_findings),
        "catalog_hyperkalemia_authoritative": True,
        "criterion_id": GUIDELINE_SLICE_CRITERION_ID,
        "legacy_rule_id": HYPERKALEMIA_RAAS_TRIPLE_RULE_ID,
        "shadow_parity": build_hyperkalemia_shadow_parity_report(
            catalog_findings=catalog_findings,
            governed_findings=governed_findings,
        ),
    }
