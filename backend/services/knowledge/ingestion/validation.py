"""Validation gates for source-extracted StructuredCriterion promotion."""

from __future__ import annotations

import re
from typing import Any

from backend.models.structured_criterion import StructuredCriterion
from backend.services.knowledge.provenance_policy import (
    PROVENANCE_SOURCE_EXTRACTED,
    has_complete_source_provenance,
)

_UCUM_EGFR = {"mL/min/1.73m2", "mL/min/{1.73_m2}"}


def normalize_section_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def validate_source_span_in_section(
    *,
    source_span_original: str,
    source_span_normalized: str,
    section_text: str,
) -> tuple[bool, str | None]:
    section_norm = normalize_section_text(section_text)
    if normalize_section_text(source_span_original) in section_norm:
        return True, None
    if normalize_section_text(source_span_normalized) in section_norm:
        return True, None
    return False, "source_span_not_substring_of_section"


def validate_schema(criterion: dict[str, Any]) -> tuple[bool, str | None]:
    try:
        StructuredCriterion.from_dict(criterion)
    except Exception as exc:  # noqa: BLE001 - surface schema errors to caller
        return False, f"schema_invalid:{exc}"
    return True, None


def validate_normalized_codes(criterion: dict[str, Any]) -> tuple[bool, str | None]:
    for code in criterion.get("subjectCodes") or []:
        if not code.get("system") or not code.get("code"):
            return False, "subject_code_incomplete"
    applicability = criterion.get("applicability") or {}
    if applicability.get("factType") == "lab" and not applicability.get("code"):
        return False, "lab_code_missing"
    return True, None


def validate_unit(criterion: dict[str, Any]) -> tuple[bool, str | None]:
    applicability = criterion.get("applicability") or {}
    if applicability.get("factType") != "lab":
        return True, None
    unit = str(applicability.get("unit") or "")
    code = str(applicability.get("code") or "")
    if code == "egfr" and unit not in _UCUM_EGFR:
        return False, f"invalid_egfr_unit:{unit}"
    return True, None


def validate_source_fidelity(
    *,
    criterion: dict[str, Any],
    section_text: str,
) -> tuple[bool, list[str]]:
    gaps: list[str] = []
    if criterion.get("provenanceClassification") != PROVENANCE_SOURCE_EXTRACTED:
        gaps.append("not_source_extracted")
    if not has_complete_source_provenance(criterion):
        gaps.append("incomplete_source_provenance")

    provenance = criterion.get("sourceProvenance") or {}
    span_ok, span_reason = validate_source_span_in_section(
        source_span_original=str(provenance.get("sourceSpanOriginal") or provenance.get("sourceSpan") or ""),
        source_span_normalized=str(provenance.get("sourceSpanNormalized") or provenance.get("sourceSpan") or ""),
        section_text=section_text,
    )
    if not span_ok:
        gaps.append(span_reason or "source_span_invalid")

    for validator in (validate_schema, validate_normalized_codes, validate_unit):
        ok, reason = validator(criterion)
        if not ok and reason:
            gaps.append(reason)

    return not gaps, gaps


def promote_validated_criterion(
    criterion: dict[str, Any],
    *,
    validation_record_id: str,
    clinical_reviewer: str = "automated_test_promotion",
) -> dict[str, Any]:
    """Explicit promotion gate — never called automatically by the ingestion pipeline."""
    promoted = dict(criterion)
    promoted["lifecycleStatus"] = "active"
    promoted["validationMethod"] = "human_pharmacist_review"
    provenance = dict(promoted.get("sourceProvenance") or {})
    provenance["validationRecordId"] = validation_record_id
    provenance["clinicalReviewer"] = clinical_reviewer
    promoted["sourceProvenance"] = provenance
    return promoted
