"""
Neutral contraindication detection utilities for Clinical Intelligence.

Reusable mechanics: patient-state normalization, trigger matching, label
section scanning, medication resolution, rule applicability, deduplication.

The authoritative finding producer is
``backend.services.intelligence.families.contraindications``.
"""

from __future__ import annotations

import re

from backend.models.finding import DEFAULT_REFERENCE_URL
from backend.reference_db import load_contraindication_critical_catalog
from backend.services.clinical.allergy_detection import (
    _get_ingredients,
    _get_label_sections_for_med,
    _normalize,
)
from backend.services.findings.emitter import (
    emit_finding,
    evidence_from_label,
    finding_to_legacy_dict,
)
from backend.services.knowledge.contraindication_catalog import (
    label_keywords,
    trigger_definitions,
    trigger_display,
    trigger_recommendation,
)
from backend.services.knowledge.contraindication_rules import (
    CONTRAINDICATION_MARKERS,
    CONTRAINDICATION_SECTIONS,
    NEGATIVE_CONTRAINDICATION_PHRASES,
    SEVERITY_PRIORITY,
)
from backend.services.reports.clinical_text import truncate_excerpt


def _split_sentences(text: str) -> list[str]:
    if not text:
        return []
    return [part.strip() for part in re.split(r"(?<=[.;])\s+", text) if part.strip()]


def _is_contraindication_sentence(sentence: str) -> bool:
    lower = sentence.lower()
    if any(phrase in lower for phrase in NEGATIVE_CONTRAINDICATION_PHRASES):
        return False
    return any(marker in lower for marker in CONTRAINDICATION_MARKERS)


def _condition_text(patient: dict) -> str:
    parts = [str(item) for item in patient.get("conditions") or [] if item]
    return " ".join(parts).lower()


def _pregnancy_applicable(patient: dict | None) -> bool:
    """Pregnancy rules apply only when explicitly pregnant and not implausible for age."""
    patient = patient or {}
    if patient.get("pregnant") is not True:
        return False
    age = patient.get("age")
    if age is not None and int(age) >= 55:
        return False
    return True


def _active_patient_triggers(patient: dict | None, catalog: dict) -> set[str]:
    patient = patient or {}
    active: set[str] = set()
    labs = patient.get("labs") or {}
    condition_blob = _condition_text(patient)
    triggers = trigger_definitions(catalog)

    for trigger_id, definition in triggers.items():
        if trigger_id == "pregnancy" or str(trigger_id).startswith("pregnancy"):
            if not _pregnancy_applicable(patient):
                continue

        for field in definition.get("patient_fields") or []:
            if field in {"pregnant", "pregnancy", "pregnancy_trimester"}:
                if not _pregnancy_applicable(patient):
                    continue
            if patient.get(field) is True:
                active.add(trigger_id)

        thresholds = definition.get("lab_thresholds") or {}
        egfr_lt = thresholds.get("egfr_lt")
        if egfr_lt is not None and labs.get("egfr") is not None:
            if float(labs["egfr"]) < float(egfr_lt):
                active.add(trigger_id)

        potassium_gt = thresholds.get("potassium_gt")
        if potassium_gt is not None and labs.get("potassium") is not None:
            if float(labs["potassium"]) > float(potassium_gt):
                active.add(trigger_id)

        for keyword in definition.get("condition_keywords") or []:
            if str(keyword).lower() in condition_blob:
                active.add(trigger_id)

    return active


def _sentence_matches_trigger(sentence: str, trigger_id: str, catalog: dict) -> bool:
    lower = sentence.lower()
    keywords = label_keywords(catalog, trigger_id)
    return any(keyword in lower for keyword in keywords)


def _clean_label_sentence(sentence: str) -> str:
    cleaned = re.sub(
        r"^(CONTRAINDICATIONS|WARNINGS|BOXED WARNING|PRECAUTIONS|DRUG INTERACTIONS)\s*",
        "",
        sentence.strip(),
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def _summarize_sentence(sentence: str, limit: int = 250) -> str:
    """Short excerpt for internal storage — clinician JSON uses excerpt_display."""
    return truncate_excerpt(sentence, max_length=limit)


def _recommendation_for_trigger(
    catalog: dict,
    trigger_id: str,
    sentence: str | None = None,
) -> str:
    if sentence and _is_contraindication_sentence(sentence):
        cleaned = _clean_label_sentence(sentence)
        if len(cleaned) >= 20:
            return cleaned
    return trigger_recommendation(catalog, trigger_id)


def _evidence_source_label(source: str, match_type: str) -> str:
    lower = (source or "").lower()
    if match_type == "label_hypersensitivity":
        return "FDA DailyMed (hypersensitivity)"
    if "DailyMed" in source or match_type == "label_contraindication":
        return "FDA DailyMed"
    return source


def _merge_contraindication_findings(
    findings: list[dict],
    catalog: dict,
) -> list[dict]:
    """Merge duplicate med+condition rows from label and curated sources."""
    severity_rank = {"high": 3, "moderate": 2, "low": 1}
    grouped: dict[tuple[str, str], dict] = {}

    for entry in findings:
        medication = entry.get("medication") or ""
        condition = entry.get("matched_condition") or ""
        key = (_normalize(medication), condition)
        match_type = entry.get("match_type") or "unknown"

        if key not in grouped:
            default_summary = trigger_recommendation(catalog, condition)
            if condition not in trigger_definitions(catalog):
                default_summary = entry.get("recommendation") or default_summary
            grouped[key] = {
                "medication": medication,
                "raw_name": entry.get("raw_name"),
                "rxcui": entry.get("rxcui"),
                "matched_condition": condition,
                "trigger_display": trigger_display(catalog, condition),
                "severity": entry.get("severity", "high"),
                "summary": entry.get("recommendation") or default_summary,
                "recommendation": entry.get("recommendation") or default_summary,
                "confidence": "high",
                "match_type": match_type,
                "source": entry.get("source"),
                "reference_url": entry.get("reference_url"),
                "evidence": [],
                "raw_excerpts": [],
            }

        merged = grouped[key]
        if match_type == "label_contraindication":
            merged["match_type"] = match_type
            if entry.get("reference_url"):
                merged["reference_url"] = entry["reference_url"]
            if entry.get("source"):
                merged["source"] = entry["source"]
        entry_severity = entry.get("severity", "high")
        if severity_rank.get(entry_severity, 0) > severity_rank.get(merged.get("severity", "high"), 0):
            merged["severity"] = entry_severity

        if entry.get("recommendation"):
            merged["summary"] = entry["recommendation"]
            merged["recommendation"] = entry["recommendation"]

        evidence_item = {
            "source": _evidence_source_label(entry.get("source", ""), match_type),
            "type": match_type,
        }
        if entry.get("rule_id"):
            evidence_item["rule_id"] = entry["rule_id"]
        if entry.get("reference_url"):
            evidence_item["reference_url"] = entry["reference_url"]
        if entry.get("section"):
            evidence_item["section"] = entry["section"]

        evidence_key = (
            evidence_item.get("source"),
            evidence_item.get("type"),
            evidence_item.get("rule_id"),
            evidence_item.get("section"),
        )
        if evidence_key not in {
            (
                item.get("source"),
                item.get("type"),
                item.get("rule_id"),
                item.get("section"),
            )
            for item in merged["evidence"]
        }:
            merged["evidence"].append(evidence_item)

        if entry.get("label_excerpt"):
            excerpt = entry["label_excerpt"]
            if excerpt not in merged["raw_excerpts"]:
                merged["raw_excerpts"].append(excerpt)

    merged_findings = list(grouped.values())
    merged_findings.sort(
        key=lambda item: (
            severity_rank.get(item.get("severity"), 0),
            item.get("medication") or "",
        ),
        reverse=True,
    )
    return merged_findings


def _contraindication_category(trigger_id: str) -> str:
    if trigger_id == "pregnancy" or trigger_id.startswith("pregnancy"):
        return "pregnancy"
    return "contraindication"


def _emit_label_contraindication(entry: dict, catalog: dict) -> dict:
    trigger_id = entry.get("matched_condition") or "contraindication"
    category = _contraindication_category(trigger_id)
    reference_url = entry.get("reference_url") or DEFAULT_REFERENCE_URL
    recommendation = entry.get("recommendation") or ""
    label_excerpt = entry.get("label_excerpt")
    finding = emit_finding(
        category=category,
        severity=entry.get("severity", "high"),
        recommendation=recommendation,
        rationale=trigger_display(catalog, trigger_id),
        evidence=evidence_from_label(
            source=entry.get("source") or "FDA DailyMed SPL",
            reference_url=reference_url,
            citation=recommendation,
            evidence_excerpt=label_excerpt,
        ),
        confidence="high",
        medication=entry.get("medication"),
        display_name=entry.get("raw_name"),
        engine="contraindications",
        match_type=entry.get("match_type") or "label_contraindication",
        reference_url=reference_url,
        legacy_finding_type="contraindication" if category == "contraindication" else "pregnancy_safety",
        extra={
            "matched_condition": trigger_id,
            "section": entry.get("section"),
            "label_excerpt": label_excerpt,
            "trigger_display": trigger_display(catalog, trigger_id),
        },
    )
    return finding_to_legacy_dict(finding, legacy_fields=dict(entry))


def _append_finding(
    findings: list[dict],
    seen: set[tuple],
    entry: dict,
) -> None:
    key = (
        _normalize(entry.get("medication")),
        entry.get("matched_condition"),
        entry.get("source"),
        entry.get("rule_id"),
    )
    if key in seen:
        return
    seen.add(key)
    findings.append(entry)


def _scan_label_contraindications(
    med: dict,
    sections: dict,
    active_triggers: set[str],
    catalog: dict,
) -> list[dict]:
    if not sections or sections.get("error") or not active_triggers:
        return []

    drug_name = med.get("generic_name") or med.get("raw_name")
    reference_url = sections.get("_reference_url")
    findings: list[dict] = []

    for section_name in CONTRAINDICATION_SECTIONS:
        for text in sections.get(section_name, []):
            for sentence in _split_sentences(text):
                if not _is_contraindication_sentence(sentence):
                    continue
                for trigger_id in active_triggers:
                    if not _sentence_matches_trigger(sentence, trigger_id, catalog):
                        continue
                    findings.append(_emit_label_contraindication({
                        "medication": drug_name,
                        "raw_name": med.get("raw_name"),
                        "rxcui": med.get("rxcui"),
                        "matched_condition": trigger_id,
                        "severity": "high",
                        "source": "FDA DailyMed SPL",
                        "section": section_name,
                        "label_excerpt": _summarize_sentence(sentence),
                        "reference_url": reference_url,
                        "recommendation": _recommendation_for_trigger(
                            catalog, trigger_id, sentence,
                        ),
                        "match_type": "label_contraindication",
                    }, catalog))
    return findings


def _overall_severity(findings: list[dict]) -> str:
    if not findings:
        return "none"
    return max(
        findings,
        key=lambda item: SEVERITY_PRIORITY.get(item.get("severity", "low"), 0),
    ).get(
        "severity",
        "high",
    )


def detect_contraindications(
    medications: list[dict],
    patient: dict | None = None,
    *,
    dailymed_cache: dict[str, dict] | None = None,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict:
    patient = patient or {}
    catalog = load_contraindication_critical_catalog()
    active_triggers = _active_patient_triggers(patient, catalog)
    allergies = patient.get("allergies") or []

    if not active_triggers and not allergies:
        return {
            "contraindication_count": 0,
            "overall_severity": "none",
            "contraindications": [],
            "patient_triggers_evaluated": [],
            "coverage_note": (
                "No pregnancy flag, contraindication-relevant labs, conditions, or allergies "
                "documented; FDA label contraindication scan skipped."
            ),
        }

    dose_documents = None
    try:
        from backend.dose_rule_db import load_dose_documents

        dose_documents = load_dose_documents()
    except Exception:
        dose_documents = None

    findings: list[dict] = []
    seen: set[tuple] = set()

    for med in medications:
        if med.get("status") != "found":
            continue

        label_sections = _get_label_sections_for_med(
            med,
            dose_documents,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
        )

        for entry in _scan_label_contraindications(
            med, label_sections, active_triggers, catalog,
        ):
            _append_finding(findings, seen, entry)

        # Allergy × medication findings are owned by clinical intelligence allergy family
        # (DailyMed primary + MedlinePlus supporting). Do not twin them here as
        # label_hypersensitivity contraindications.

    findings = _merge_contraindication_findings(findings, catalog)
    from backend.services.clinical.pregnancy_co_sources import attach_pregnancy_co_sources

    findings = [attach_pregnancy_co_sources(finding) for finding in findings]

    return {
        "contraindication_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "contraindications": findings,
        "patient_triggers_evaluated": sorted(active_triggers),
        "coverage_note": (
            "Contraindications evaluated via FDA DailyMed contraindication sections "
            "when pregnancy, labs, or conditions are documented. "
            "Documented allergy conflicts are evaluated separately by the allergy module."
        ),
    }
