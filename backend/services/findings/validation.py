"""Finding validation helpers."""

from __future__ import annotations

from backend.models.finding import Finding, normalize_confidence
from backend.services.reports.evidence_metadata import ALLOWED_CONFIDENCE, ALLOWED_SOURCE_TYPES


def validate_finding(finding: Finding, *, finding_id: str | None = None) -> list[str]:
    prefix = f"{finding_id or finding.resolved_finding_id()}: "
    errors: list[str] = []

    if not finding.category:
        errors.append(f"{prefix}missing category")
    if not finding.severity:
        errors.append(f"{prefix}missing severity")
    if not finding.recommendation:
        errors.append(f"{prefix}missing recommendation")
    if not finding.rationale:
        errors.append(f"{prefix}missing rationale")
    if normalize_confidence(finding.confidence) not in ALLOWED_CONFIDENCE:
        errors.append(f"{prefix}missing or invalid confidence")
    if not finding.evidence:
        errors.append(f"{prefix}missing evidence")

    for index, item in enumerate(finding.evidence):
        label = f"{prefix}evidence[{index}]"
        if not item.source:
            errors.append(f"{label} missing source")
        if item.source_type not in ALLOWED_SOURCE_TYPES:
            errors.append(f"{label} invalid or missing source_type")
        if not item.reference_url or not str(item.reference_url).startswith("http"):
            errors.append(f"{label} missing reference_url")
        if not item.citation and not item.evidence_excerpt:
            errors.append(f"{label} missing citation or evidence_excerpt")

    return errors


def validate_canonical_findings(
    findings: list[Finding],
    *,
    strict: bool = True,
) -> list[str]:
    errors: list[str] = []
    for finding in findings:
        errors.extend(validate_finding(finding))
    if strict and errors:
        from backend.services.reports.evidence_metadata import EvidenceValidationError

        raise EvidenceValidationError("; ".join(errors))
    return errors
