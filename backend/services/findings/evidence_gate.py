"""Evidence gate — validates findings before clinician-facing emission."""

from __future__ import annotations

import os
import re
from typing import Any, Literal

from backend.models.clinical_contract import (
    ClinicalEvidence,
    ClinicalFinding,
    ClinicalRecommendation,
    EvidenceGateReport,
    PatientFactReference,
)

GateMode = Literal["report_only", "enforce"]

_CLINICIAN_SOURCE_TYPES = frozenset({"dailymed_label", "guideline_rag"})
_MEDLINE_SOURCE = "medlineplus"

_DAILYMED_MARKERS = re.compile(
    r"dailymed|openfda|fda\s+label|fda\s+spl|drug\s+label",
    re.I,
)
_GUIDELINE_MARKERS = re.compile(
    r"guideline|acc/|aha/|ada/|kdigo|standards\s+of\s+care|society",
    re.I,
)
_MEDLINE_MARKERS = re.compile(r"medline\s*plus|medlineplus|patient\s+drug\s+information", re.I)


def evidence_gate_mode() -> GateMode:
    raw = (os.environ.get("OPENRX_EVIDENCE_GATE_MODE") or "report_only").strip().lower()
    if raw == "enforce":
        return "enforce"
    return "report_only"


def _evidence_has_excerpt(evidence: ClinicalEvidence) -> bool:
    return bool((evidence.excerpt or "").strip())


def _evidence_has_provenance(evidence: ClinicalEvidence) -> bool:
    return bool(
        evidence.documentVersion
        or evidence.retrievedAt
        or evidence.labelVersion
        or evidence.labelSetId
        or evidence.chunkId
    )


def _is_clinician_authority(evidence: ClinicalEvidence) -> bool:
    if evidence.sourceType in _CLINICIAN_SOURCE_TYPES:
        return True
    if evidence.sourceId:
        return True
    blob = " ".join(
        filter(
            None,
            [
                evidence.sourceTitle,
                evidence.organization or "",
            ],
        )
    )
    return bool(_DAILYMED_MARKERS.search(blob) or _GUIDELINE_MARKERS.search(blob))


def _is_medlineplus_only(evidence: list[ClinicalEvidence]) -> bool:
    if not evidence:
        return False
    has_medline = False
    for item in evidence:
        if item.sourceType == _MEDLINE_SOURCE or _MEDLINE_MARKERS.search(
            item.sourceTitle or ""
        ):
            has_medline = True
            continue
        if _is_clinician_authority(item):
            return False
    return has_medline


def _is_treatment_change(recommendation: ClinicalRecommendation) -> bool:
    return recommendation.recommendationType not in {"informational", "review"}


def validate_clinical_finding(finding: ClinicalFinding) -> list[str]:
    """Return human-readable reasons the finding fails the evidence gate."""
    failures: list[str] = []

    if not finding.patientFacts:
        failures.append("missing_patient_fact_reference")

    named_evidence = [
        item for item in finding.evidence if (item.sourceTitle or "").strip()
    ]
    if not named_evidence:
        failures.append("missing_named_evidence_source")

    excerpted = [item for item in finding.evidence if _evidence_has_excerpt(item)]
    if not excerpted:
        failures.append("missing_evidence_excerpt")

    clinician_authority = [item for item in finding.evidence if _is_clinician_authority(item)]
    if _is_treatment_change(finding.recommendation) and not clinician_authority:
        failures.append("missing_dailymed_or_guideline_evidence")

    if _is_treatment_change(finding.recommendation) and _is_medlineplus_only(finding.evidence):
        failures.append("medlineplus_only_for_clinician_treatment_change")

    if finding.evidence and not any(_evidence_has_provenance(item) for item in finding.evidence):
        failures.append("missing_version_or_retrieval_provenance")

    if not (finding.recommendation.clinicianPrompt or "").strip():
        failures.append("missing_clinician_prompt")

    if not finding.recommendation.triggeringPatientFactIds:
        failures.append("recommendation_missing_triggering_patient_facts")

    if not finding.recommendation.supportingEvidenceIds:
        failures.append("recommendation_missing_supporting_evidence")

    # Phase 1C: reject non-active structured criteria when present.
    # Until migration, findings without structuredCriterionId pass this check.

    return failures


def apply_evidence_gate(
    findings: list[ClinicalFinding],
    *,
    mode: GateMode | None = None,
) -> tuple[list[ClinicalFinding], EvidenceGateReport]:
    """
    Validate findings against the evidence gate.

    In report_only mode, all findings are returned but failures are logged in the
    report. In enforce mode, failing findings are suppressed from clinician output.
    """
    active_mode = mode or evidence_gate_mode()
    passed: list[ClinicalFinding] = []
    suppressed: list[dict[str, Any]] = []
    reasons: dict[str, list[str]] = {}

    for finding in findings:
        failures = validate_clinical_finding(finding)
        if failures:
            reasons[finding.id] = failures
            suppressed.append({
                "id": finding.id,
                "category": finding.category,
                "title": finding.title,
                "reasons": failures,
            })
            if active_mode == "enforce":
                continue
        passed.append(finding)

    report = EvidenceGateReport(
        mode=active_mode,
        total_candidates=len(findings),
        would_pass=len(findings) - len(suppressed),
        would_suppress=len(suppressed),
        suppressed_findings=suppressed,
        suppression_reasons=reasons,
    )
    return passed, report
