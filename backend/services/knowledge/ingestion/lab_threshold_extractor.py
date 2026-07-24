"""Generic lab-threshold criterion extraction from SPL section text."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from backend.services.dosing.parser import parse_renal_bands
from backend.services.knowledge.ingestion.versions import LAB_THRESHOLD_EXTRACTOR_VERSION

_EGFR_UNIT = "mL/min/1.73m2"
_LAB_CODE = "egfr"
_LAB_SYSTEM = "loinc"
_LAB_DISPLAY = "eGFR"


@dataclass
class ExtractedLabThresholdCandidate:
    section_key: str
    source_span_original: str
    source_span_normalized: str
    lab_code: str
    lab_system: str
    lab_display: str
    lab_unit: str
    operator: str
    threshold_value: float
    criterion_type: str
    source_action: str
    source_strength: str
    action: str
    extractor_version: str = LAB_THRESHOLD_EXTRACTOR_VERSION

    def applicability(self) -> dict[str, Any]:
        return {
            "kind": "comparison",
            "factType": "lab",
            "code": self.lab_code,
            "operator": self.operator,
            "value": self.threshold_value,
            "unit": self.lab_unit,
        }


def _normalize_span(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _detect_lab_metric(text: str) -> tuple[str, str, str]:
    lower = text.lower()
    if "crcl" in lower or "creatinine clearance" in lower:
        return "crcl", "loinc", "Creatinine clearance"
    return _LAB_CODE, _LAB_SYSTEM, _LAB_DISPLAY


def _metric_unit(metric_code: str) -> str:
    if metric_code == "crcl":
        return "mL/min"
    return _EGFR_UNIT


def _bands_to_candidates(section_key: str, text: str) -> list[ExtractedLabThresholdCandidate]:
    candidates: list[ExtractedLabThresholdCandidate] = []
    bands = parse_renal_bands(text)
    metric_code, metric_system, metric_display = _detect_lab_metric(text)
    unit = _metric_unit(metric_code)

    for band in bands:
        action = str(band.get("action") or "review").lower()
        clause = str(band.get("how_to_adjust") or "").strip()
        if not clause:
            continue
        original_span = clause
        normalized_span = _normalize_span(clause)

        if action == "contraindicated":
            threshold = band.get("max")
            if threshold is None:
                continue
            # parse_renal_bands stores max as threshold-0.1 for strict clauses; recover integer threshold.
            threshold_value = float(threshold)
            if threshold_value % 1 != 0:
                threshold_value = round(threshold_value + 0.1)
            candidates.append(
                ExtractedLabThresholdCandidate(
                    section_key=section_key,
                    source_span_original=original_span,
                    source_span_normalized=normalized_span,
                    lab_code=metric_code,
                    lab_system=metric_system,
                    lab_display=metric_display,
                    lab_unit=unit,
                    operator="<",
                    threshold_value=threshold_value,
                    criterion_type="renal_contraindication",
                    source_action=normalized_span,
                    source_strength="contraindicated",
                    action="avoid",
                )
            )
            continue

        if action in {"reduce", "reduce_dose", "review", "review_dose"} and band.get("max") is not None:
            threshold_value = float(band["max"])
            if threshold_value % 1 != 0:
                threshold_value = round(threshold_value + 0.1)
            candidates.append(
                ExtractedLabThresholdCandidate(
                    section_key=section_key,
                    source_span_original=original_span,
                    source_span_normalized=normalized_span,
                    lab_code=metric_code,
                    lab_system=metric_system,
                    lab_display=metric_display,
                    lab_unit=unit,
                    operator="<",
                    threshold_value=threshold_value,
                    criterion_type="renal_dose_adjustment",
                    source_action=normalized_span,
                    source_strength="major",
                    action="reduce_dose",
                )
            )

    return candidates


def extract_lab_threshold_candidates_from_section(
    *,
    section_key: str,
    section_text: str,
) -> list[ExtractedLabThresholdCandidate]:
    """Extract renal lab threshold candidates from one SPL section body."""
    if not section_text or not section_text.strip():
        return []
    return _bands_to_candidates(section_key, section_text)


def extract_lab_threshold_candidates_from_spl(
    section_lists: dict[str, list[str]],
    *,
    section_keys: tuple[str, ...] | None = None,
) -> list[ExtractedLabThresholdCandidate]:
    from backend.services.knowledge.ingestion.section_selector import (
        RENAL_INGESTION_SECTION_KEYS,
        iter_renal_ingestion_sections,
    )

    keys = section_keys or RENAL_INGESTION_SECTION_KEYS
    candidates: list[ExtractedLabThresholdCandidate] = []
    seen: set[str] = set()
    for section_key, text in iter_renal_ingestion_sections(section_lists):
        if section_key not in keys:
            continue
        for candidate in extract_lab_threshold_candidates_from_section(
            section_key=section_key,
            section_text=text,
        ):
            fingerprint = hashlib.sha256(
                f"{candidate.section_key}|{candidate.source_span_normalized}|"
                f"{candidate.operator}|{candidate.threshold_value}|{candidate.criterion_type}".encode()
            ).hexdigest()
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            candidates.append(candidate)
    return candidates
