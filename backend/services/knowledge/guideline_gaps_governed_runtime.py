"""Family #12 governed runtime — registry-driven catalog migration slices."""

from __future__ import annotations

import os
from typing import Any

from backend.models.finding import Finding
from backend.services.findings.adapters import adapt_guideline_gap_report
from backend.services.findings.emitter import finding_to_legacy_dict
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.guideline_migration_registry import (
    load_migration_coverage_registry,
    migration_rules,
)
from backend.services.knowledge.guideline_parity import (
    AF_ANTICOAGULATION_GAP_RULE_ID,
    AF_ANTICOAGULATION_GAP_SOURCE_CRITERION_ID,
    GUIDELINE_SLICE_CRITERION_ID,
    HYPERKALEMIA_SOURCE_CRITERION_ID,
    LEGACY_RULE_ID as HYPERKALEMIA_RAAS_TRIPLE_RULE_ID,
    compare_af_anticoagulation_gap_parity,
    compare_hyperkalemia_raas_triple_parity,
    compare_registry_rule_parity,
    is_governed_finding_for_rule,
)
from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules

GOVERNED_AF_ENV = "OPENRX_GUIDELINE_GAPS_GOVERNED_AF"
GOVERNED_AF_PARITY_ENV = "OPENRX_GUIDELINE_GAPS_AF_PARITY"
GOVERNED_HYPERKALEMIA_SHADOW_ENV = "OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA"
GOVERNED_RUNTIME_MASTER_ENV = "OPENRX_GUIDELINE_GAPS_GOVERNED_RUNTIME"
CLINICAL_BRIDGE_SNAPSHOT_ID = "snap_2026_07_clinical_v1"


def _env_enabled(name: str | None) -> bool:
    if not name:
        return False
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes"}


def governed_runtime_enabled_for_rule(rule: dict[str, Any]) -> bool:
    """Return whether governed or shadow runtime is enabled for a registry rule."""
    status = str(rule.get("migration_status") or "")
    if status not in {"shadow", "governed_authoritative", "catalog_retired"}:
        return False
    flag = rule.get("runtime_authority_flag")
    if flag and _env_enabled(str(flag)):
        return True
    if status == "governed_authoritative" and _env_enabled(GOVERNED_RUNTIME_MASTER_ENV):
        return True
    if status == "catalog_retired" and _env_enabled(GOVERNED_RUNTIME_MASTER_ENV):
        return True
    rule_id = str(rule.get("rule_id") or "")
    if rule_id == AF_ANTICOAGULATION_GAP_RULE_ID and _env_enabled(GOVERNED_AF_ENV):
        return True
    return False


def governed_af_runtime_enabled() -> bool:
    return _env_enabled(GOVERNED_AF_ENV)


def governed_af_parity_enabled() -> bool:
    if governed_af_runtime_enabled():
        return True
    return _env_enabled(GOVERNED_AF_PARITY_ENV)


def governed_hyperkalemia_shadow_enabled() -> bool:
    return _env_enabled(GOVERNED_HYPERKALEMIA_SHADOW_ENV)


def _criterion_ids_for_rule(rule: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for key in ("governed_criterion_id", "catalog_criterion_id"):
        value = rule.get(key)
        if value and str(value) not in ids:
            ids.append(str(value))
    return ids


def active_governed_criterion_for_rule(
    snapshot: KnowledgeSnapshot | None,
    rule: dict[str, Any],
) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    rule_id = str(rule.get("rule_id") or "")
    for criterion_id in _criterion_ids_for_rule(rule):
        for raw in snapshot.criteria:
            raw_id = str(raw.get("id") or "")
            if raw_id == criterion_id:
                return raw
            if (
                rule_id == AF_ANTICOAGULATION_GAP_RULE_ID
                and raw_id.startswith(
                    "crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_"
                )
            ):
                return raw
    return None


def governed_runtime_available_for_rule(
    rule: dict[str, Any],
    snapshot: KnowledgeSnapshot | None = None,
) -> bool:
    snapshot = snapshot or active_knowledge_snapshot()
    return active_governed_criterion_for_rule(snapshot, rule) is not None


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


def active_governed_hyperkalemia_criterion(snapshot: KnowledgeSnapshot | None) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    for raw in snapshot.criteria:
        criterion_id = str(raw.get("id") or "")
        if criterion_id not in {GUIDELINE_SLICE_CRITERION_ID, HYPERKALEMIA_SOURCE_CRITERION_ID}:
            continue
        return raw
    return None


def governed_hyperkalemia_runtime_available(snapshot: KnowledgeSnapshot | None = None) -> bool:
    snapshot = snapshot or active_knowledge_snapshot()
    return active_governed_hyperkalemia_criterion(snapshot) is not None


def _catalog_rule_findings(
    *,
    rule_id: str,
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
        only_rule_ids={rule_id},
        risk_calculators=risk_calculators,
        guideline_recommendations=guideline_recommendations,
        guideline_routes=guideline_routes,
        guideline_evidence=guideline_evidence,
    )
    return adapt_guideline_gap_report({"findings": raw})


def _catalog_af_findings(**kwargs: Any) -> list[Finding]:
    return _catalog_rule_findings(rule_id=AF_ANTICOAGULATION_GAP_RULE_ID, **kwargs)


def _catalog_hyperkalemia_findings(**kwargs: Any) -> list[Finding]:
    return _catalog_rule_findings(rule_id=HYPERKALEMIA_RAAS_TRIPLE_RULE_ID, **kwargs)


def evaluate_governed_rule_findings(
    *,
    rule: dict[str, Any],
    patient: dict[str, Any] | None,
    medications: list[dict[str, Any]],
    snapshot: KnowledgeSnapshot | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> list[Finding]:
    snapshot = snapshot or active_knowledge_snapshot()
    if snapshot is None or active_governed_criterion_for_rule(snapshot, rule) is None:
        return []
    rule_id = str(rule.get("rule_id") or "")
    criterion_id = str(rule.get("governed_criterion_id") or rule.get("catalog_criterion_id") or "")
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )
    return [
        item
        for item in findings
        if is_governed_finding_for_rule(item, rule_id=rule_id, criterion_id=criterion_id or None)
    ]


def evaluate_governed_af_guideline_gap_findings(
    *,
    patient: dict[str, Any] | None,
    medications: list[dict[str, Any]],
    snapshot: KnowledgeSnapshot | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> list[Finding]:
    registry = load_migration_coverage_registry()
    rule = next(item for item in migration_rules(registry) if item["rule_id"] == AF_ANTICOAGULATION_GAP_RULE_ID)
    return evaluate_governed_rule_findings(
        rule=rule,
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )


def evaluate_governed_hyperkalemia_guideline_findings(
    *,
    patient: dict[str, Any] | None,
    medications: list[dict[str, Any]],
    snapshot: KnowledgeSnapshot | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> list[Finding]:
    registry = load_migration_coverage_registry()
    rule = next(
        item for item in migration_rules(registry) if item["rule_id"] == HYPERKALEMIA_RAAS_TRIPLE_RULE_ID
    )
    return evaluate_governed_rule_findings(
        rule=rule,
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )


def governed_finding_to_catalog_entry(finding: Finding, rule: dict[str, Any]) -> dict[str, Any]:
    rule_id = str(rule.get("rule_id") or "")
    route_id = str(rule.get("route_id") or (finding.extra or {}).get("route_id") or "")
    rule_type = str(rule.get("rule_type") or (finding.extra or {}).get("rule_type") or "guideline_gap")
    enriched = Finding(
        category=finding.category,
        severity=finding.severity,
        recommendation=finding.recommendation,
        rationale=finding.rationale,
        evidence=finding.evidence,
        confidence=finding.confidence,
        medication=finding.medication,
        medications=finding.medications,
        rule_id=rule_id,
        engine="clinical_intelligence",
        match_type="governed_guideline_criterion",
        reference_url=finding.reference_url,
        headline=finding.headline,
        finding_id=finding.finding_id,
        legacy_finding_type=rule_type,
        extra={
            **(finding.extra or {}),
            "rule_type": rule_type,
            "route_id": route_id,
            "evaluation_path": "governed_criteria",
            "structured_criterion_id": (finding.extra or {}).get("structured_criterion_id")
            or finding.finding_id,
        },
    )
    return finding_to_legacy_dict(
        enriched,
        legacy_fields={
            "rule_type": rule_type,
            "route_id": route_id,
        },
    )


def governed_af_finding_to_catalog_entry(finding: Finding) -> dict[str, Any]:
    registry = load_migration_coverage_registry()
    rule = next(item for item in migration_rules(registry) if item["rule_id"] == AF_ANTICOAGULATION_GAP_RULE_ID)
    entry = governed_finding_to_catalog_entry(finding, rule)
    entry["guideline"] = "ACC/AHA Atrial Fibrillation Guideline"
    return entry


def build_rule_shadow_parity_report(
    *,
    rule: dict[str, Any],
    catalog_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    rule_id = str(rule.get("rule_id") or "")
    criterion_id = str(rule.get("governed_criterion_id") or rule.get("catalog_criterion_id") or "") or None
    return compare_registry_rule_parity(
        rule_id=rule_id,
        criterion_id=criterion_id,
        legacy_findings=catalog_findings,
        governed_findings=governed_findings,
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


def merge_governed_rule_runtime_findings(
    *,
    rule: dict[str, Any],
    catalog_findings: list[dict[str, Any]],
    governed_findings: list[Finding],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rule_id = str(rule.get("rule_id") or "")
    governed_entries = [governed_finding_to_catalog_entry(item, rule) for item in governed_findings]
    merged = [item for item in catalog_findings if str(item.get("rule_id") or "") != rule_id]
    merged.extend(governed_entries)
    runtime_metadata = {
        "enabled": True,
        "slice": rule_id,
        "governed_runtime_enabled": True,
        "governed_finding_count": len(governed_entries),
        "catalog_suppressed": True,
        "authoritative_path": "governed_criteria",
        "criterion_id": rule.get("governed_criterion_id") or rule.get("catalog_criterion_id"),
        "legacy_rule_id": rule_id,
    }
    return merged, runtime_metadata


def merge_governed_af_runtime_findings(
    *,
    catalog_findings: list[dict[str, Any]],
    governed_findings: list[Finding],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    registry = load_migration_coverage_registry()
    rule = next(item for item in migration_rules(registry) if item["rule_id"] == AF_ANTICOAGULATION_GAP_RULE_ID)
    merged, runtime_metadata = merge_governed_rule_runtime_findings(
        rule=rule,
        catalog_findings=catalog_findings,
        governed_findings=governed_findings,
    )
    runtime_metadata["slice"] = "guideline_af_anticoagulation_gap"
    runtime_metadata["catalog_af_suppressed"] = True
    return merged, runtime_metadata


def build_rule_shadow_runtime_metadata(
    *,
    rule: dict[str, Any],
    catalog_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    rule_id = str(rule.get("rule_id") or "")
    return {
        "enabled": True,
        "slice": rule_id,
        "authoritative_path": "catalog",
        "governed_runtime_enabled": False,
        "governed_finding_count": len(governed_findings),
        "catalog_authoritative": True,
        "criterion_id": rule.get("governed_criterion_id") or rule.get("catalog_criterion_id"),
        "legacy_rule_id": rule_id,
        "shadow_parity": build_rule_shadow_parity_report(
            rule=rule,
            catalog_findings=catalog_findings,
            governed_findings=governed_findings,
        ),
    }


def build_hyperkalemia_shadow_runtime_metadata(
    *,
    catalog_findings: list[Finding],
    governed_findings: list[Finding],
) -> dict[str, Any]:
    registry = load_migration_coverage_registry()
    rule = next(
        item for item in migration_rules(registry) if item["rule_id"] == HYPERKALEMIA_RAAS_TRIPLE_RULE_ID
    )
    metadata = build_rule_shadow_runtime_metadata(
        rule=rule,
        catalog_findings=catalog_findings,
        governed_findings=governed_findings,
    )
    metadata["slice"] = "guideline_hyperkalemia_raas_triple"
    metadata["catalog_hyperkalemia_authoritative"] = True
    metadata["catalog_authoritative"] = True
    return metadata


def apply_registry_governed_runtime(
    *,
    findings: list[dict[str, Any]],
    governed_runtime: dict[str, Any],
    patient: dict[str, Any] | None,
    medications: list[dict[str, Any]],
    conditions: list[str],
    active_route_ids: set[str],
    risk_calculators: dict[str, Any] | None,
    guideline_recommendations: dict[str, Any] | None,
    guideline_routes: list[dict[str, Any]] | None,
    guideline_evidence: list[dict[str, Any]] | None,
    snapshot: KnowledgeSnapshot | None,
    registry: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Apply registry-configured governed authoritative and shadow slices."""
    payload = registry or load_migration_coverage_registry()
    runtime = dict(governed_runtime)
    snapshot = snapshot or active_knowledge_snapshot()
    authoritative_slices: list[dict[str, Any]] = []
    shadow_slices: dict[str, Any] = {}

    for rule in migration_rules(payload):
        rule_id = str(rule.get("rule_id") or "")
        status = str(rule.get("migration_status") or "")
        if not governed_runtime_enabled_for_rule(rule):
            if status in {"shadow", "governed_authoritative", "catalog_retired"} and governed_runtime_available_for_rule(
                rule, snapshot
            ):
                shadow_key = (
                    "hyperkalemia_shadow"
                    if rule_id == HYPERKALEMIA_RAAS_TRIPLE_RULE_ID
                    else f"{rule_id}_shadow"
                )
                shadow_slices[shadow_key] = {
                    "enabled": False,
                    "available": True,
                    "authoritative_path": "catalog",
                    "reason": "shadow_not_enabled"
                    if status == "shadow"
                    else "governed_runtime_not_enabled",
                }
            continue
        if not governed_runtime_available_for_rule(rule, snapshot):
            shadow_slices[rule_id] = {
                "enabled": False,
                "available": False,
                "authoritative_path": "catalog",
                "reason": "criterion_unavailable_in_active_snapshot",
            }
            continue

        governed_findings = evaluate_governed_rule_findings(
            rule=rule,
            patient=patient,
            medications=medications,
            snapshot=snapshot,
            risk_calculators=risk_calculators,
        )
        catalog_rule_findings = _catalog_rule_findings(
            rule_id=rule_id,
            medications=medications,
            patient=patient,
            conditions=conditions,
            active_route_ids=active_route_ids,
            risk_calculators=risk_calculators,
            guideline_recommendations=guideline_recommendations,
            guideline_routes=guideline_routes,
            guideline_evidence=guideline_evidence,
        )

        if status in {"governed_authoritative", "catalog_retired"}:
            findings, slice_metadata = merge_governed_rule_runtime_findings(
                rule=rule,
                catalog_findings=findings,
                governed_findings=governed_findings,
            )
            slice_metadata["shadow_parity"] = build_rule_shadow_parity_report(
                rule=rule,
                catalog_findings=catalog_rule_findings,
                governed_findings=governed_findings,
            )
            authoritative_slices.append(slice_metadata)
            runtime["enabled"] = True
        elif status == "shadow":
            shadow_key = (
                "hyperkalemia_shadow"
                if rule_id == HYPERKALEMIA_RAAS_TRIPLE_RULE_ID
                else f"{rule_id}_shadow"
            )
            if rule_id == HYPERKALEMIA_RAAS_TRIPLE_RULE_ID:
                shadow_slices[shadow_key] = build_hyperkalemia_shadow_runtime_metadata(
                    catalog_findings=catalog_rule_findings,
                    governed_findings=governed_findings,
                )
            else:
                shadow_slices[shadow_key] = build_rule_shadow_runtime_metadata(
                    rule=rule,
                    catalog_findings=catalog_rule_findings,
                    governed_findings=governed_findings,
                )

    if authoritative_slices:
        runtime["authoritative_path"] = "governed_criteria"
        runtime["slices"] = authoritative_slices
        if len(authoritative_slices) == 1:
            runtime.update(authoritative_slices[0])
    runtime.update(shadow_slices)
    return findings, runtime


def catalog_skip_rule_ids_for_runtime(
    registry: dict[str, Any] | None = None,
    snapshot: KnowledgeSnapshot | None = None,
) -> set[str]:
    payload = registry or load_migration_coverage_registry()
    snapshot = snapshot or active_knowledge_snapshot()
    skip: set[str] = set()
    for rule in migration_rules(payload):
        status = str(rule.get("migration_status") or "")
        if status not in {"governed_authoritative", "catalog_retired"}:
            continue
        if not rule.get("catalog_runtime_skipped_when_authoritative"):
            continue
        if not governed_runtime_enabled_for_rule(rule):
            continue
        skip.add(str(rule.get("rule_id") or ""))
    return skip
