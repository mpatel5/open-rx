"""Orchestrate Phase 1B clinical analysis bundle for API responses."""

from __future__ import annotations

from typing import Any

from backend.services.findings.analysis_version import build_analysis_version
from backend.services.findings.clinical_finding_builder import (
    build_clinical_findings_from_pipeline,
    mark_provenance_status,
)
from backend.services.findings.evidence_gate import apply_evidence_gate


def build_clinical_analysis_bundle(result: dict) -> dict[str, Any]:
    """
    Build analysis version, canonical findings, and evidence gate report.

    Legacy ``summary.actions`` remain unchanged; this bundle is additive.
    """
    analysis_version = build_analysis_version(result)
    candidates = build_clinical_findings_from_pipeline(
        result,
        analysis_id=analysis_version.analysisId,
    )
    gated_findings, gate_report = apply_evidence_gate(candidates)
    mark_provenance_status(gated_findings, gate_report.suppression_reasons)

    return {
        "analysis_version": analysis_version.to_dict(),
        "clinical_findings": [finding.to_dict() for finding in gated_findings],
        "evidence_gate": gate_report.to_dict(),
    }
