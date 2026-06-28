"""
Contraindication screening — FDA DailyMed label + patient context + curated rules.

MVP approach (no society guideline database):
  1. Parse Contraindications / boxed-warning sections from prefetched DailyMed labels
  2. Match contraindication sentences against active patient triggers
     (pregnancy, labs, conditions, documented allergies)
  3. Apply a small curated critical-rule JSON for high-yield pairs
"""

from __future__ import annotations

import re

from backend.reference_db import load_contraindication_critical_catalog
from backend.services.safety.allergies import (
    _build_allergy_profile,
    _get_drug_classes,
    _get_ingredients,
    _get_label_sections_for_med,
    _normalize,
    _scan_terms,
)

CONTRAINDICATION_SECTIONS = ("contraindications", "boxed_warning")

CONTRAINDICATION_MARKERS = (
    "contraindicated",
    "contraindication",
    "do not use in",
    "do not use during",
    "do not use ",
    "do not administer to",
    "should not be used in",
    "must not be used in",
    "not recommended in patients with",
    "is contraindicated in",
)

NEGATIVE_CONTRAINDICATION_PHRASES = (
    "not contraindicated",
    "no contraindication",
    "without evidence of clinically significant",
    "no known contraindication",
)

HYPERSENSITIVITY_LABEL_TERMS = (
    "hypersensitivity",
    "allergic reaction",
    "allergy to",
    "history of allergy",
    "anaphylaxis",
)


def _trigger_definitions(catalog: dict) -> dict[str, dict]:
    return catalog.get("triggers") or {}


def _label_keywords(catalog: dict, trigger_id: str) -> tuple[str, ...]:
    trigger = _trigger_definitions(catalog).get(trigger_id) or {}
    return tuple(trigger.get("label_keywords") or [])


def _trigger_recommendation(catalog: dict, trigger_id: str) -> str:
    trigger = _trigger_definitions(catalog).get(trigger_id) or {}
    if trigger.get("recommendation"):
        return str(trigger["recommendation"])
    return f"Avoid use when {trigger_id.replace('_', ' ')} is present."


def load_contraindication_rules() -> list[dict]:
    catalog = load_contraindication_critical_catalog()
    return list(catalog.get("rules") or [])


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


def _active_patient_triggers(patient: dict | None, catalog: dict) -> set[str]:
    patient = patient or {}
    active: set[str] = set()
    labs = patient.get("labs") or {}
    condition_blob = _condition_text(patient)
    triggers = _trigger_definitions(catalog)

    for trigger_id, definition in triggers.items():
        for field in definition.get("patient_fields") or []:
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
    keywords = _label_keywords(catalog, trigger_id)
    return any(keyword in lower for keyword in keywords)


def _summarize_sentence(sentence: str, limit: int = 220) -> str:
    cleaned = re.sub(r"\s+", " ", sentence.strip())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _recommendation_for_trigger(
    catalog: dict,
    trigger_id: str,
    sentence: str | None = None,
) -> str:
    if sentence and _is_contraindication_sentence(sentence):
        summary = _summarize_sentence(sentence, 180)
        if len(summary) >= 20:
            return summary
    return _trigger_recommendation(catalog, trigger_id)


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


def _ingredient_matches_keywords(med: dict, keywords: list[str]) -> str | None:
    normalized_keywords = {_normalize(keyword) for keyword in keywords if keyword}
    for ingredient in _get_ingredients(med):
        if ingredient in normalized_keywords:
            return ingredient
        for keyword in normalized_keywords:
            if keyword in ingredient or ingredient in keyword:
                return ingredient
    return None


def _class_matches_keywords(med: dict, keywords: list[str]) -> str | None:
    med_classes = _get_drug_classes(med)
    for keyword in keywords:
        keyword = _normalize(keyword)
        if not keyword:
            continue
        for med_class in med_classes:
            if keyword in med_class or med_class in keyword:
                return med_class
    return None


def _med_matches_curated_rule(med: dict, rule: dict) -> str | None:
    ingredient_hit = _ingredient_matches_keywords(med, rule.get("ingredient_keywords") or [])
    if ingredient_hit:
        return ingredient_hit
    class_hit = _class_matches_keywords(med, rule.get("rxclass_keywords") or [])
    if class_hit:
        return class_hit
    return None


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
                    findings.append({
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
                    })
    return findings


def _scan_allergy_contraindications(
    med: dict,
    sections: dict,
    allergies: list[str],
    medications: list[dict],
) -> list[dict]:
    if not allergies or not sections or sections.get("error"):
        return []

    drug_name = med.get("generic_name") or med.get("raw_name")
    reference_url = sections.get("_reference_url")
    findings: list[dict] = []
    profiles = [_build_allergy_profile(allergy, medications) for allergy in allergies]

    for profile in profiles:
        if profile.get("sulfonamide_mode"):
            continue

        terms = _scan_terms(profile)
        if not terms:
            continue

        for section_name in CONTRAINDICATION_SECTIONS:
            for text in sections.get(section_name, []):
                for sentence in _split_sentences(text):
                    lower = sentence.lower()
                    if not _is_contraindication_sentence(sentence):
                        continue
                    if not any(term in lower for term in HYPERSENSITIVITY_LABEL_TERMS):
                        continue
                    if not any(term in lower for term in terms):
                        continue
                    findings.append({
                        "medication": drug_name,
                        "raw_name": med.get("raw_name"),
                        "rxcui": med.get("rxcui"),
                        "matched_condition": profile["original"],
                        "severity": "high",
                        "source": "FDA DailyMed SPL",
                        "section": section_name,
                        "label_excerpt": _summarize_sentence(sentence),
                        "reference_url": reference_url,
                        "recommendation": (
                            f"Avoid {drug_name} in patients with documented "
                            f"'{profile['original']}' hypersensitivity."
                        ),
                        "match_type": "label_hypersensitivity",
                    })
                    break
    return findings


def _evaluate_curated_rules(
    med: dict,
    active_triggers: set[str],
    catalog: dict,
) -> list[dict]:
    if not active_triggers:
        return []

    drug_name = med.get("generic_name") or med.get("raw_name")
    findings: list[dict] = []

    for rule in catalog.get("rules") or []:
        trigger_id = rule.get("trigger_id")
        if trigger_id not in active_triggers:
            continue
        matched_value = _med_matches_curated_rule(med, rule)
        if not matched_value:
            continue
        findings.append({
            "medication": drug_name,
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "matched_condition": trigger_id,
            "severity": rule.get("severity", "high"),
            "source": "Critical contraindication catalog",
            "rule_id": rule.get("rule_id"),
            "matched_value": matched_value,
            "recommendation": rule.get("recommendation")
            or _trigger_recommendation(catalog, trigger_id),
            "match_type": "curated_rule",
        })
    return findings


def _overall_severity(findings: list[dict]) -> str:
    if not findings:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1}
    return max(findings, key=lambda item: priority.get(item.get("severity", "low"), 0)).get(
        "severity",
        "high",
    )


def check_contraindications(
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

        for entry in _scan_allergy_contraindications(
            med,
            label_sections,
            allergies,
            medications,
        ):
            _append_finding(findings, seen, entry)

        for entry in _evaluate_curated_rules(med, active_triggers, catalog):
            _append_finding(findings, seen, entry)

    findings.sort(
        key=lambda item: (
            {"high": 3, "moderate": 2, "low": 1}.get(item.get("severity"), 0),
            item.get("medication") or "",
        ),
        reverse=True,
    )

    return {
        "contraindication_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "contraindications": findings,
        "patient_triggers_evaluated": sorted(active_triggers),
        "coverage_note": (
            "Contraindications evaluated via FDA DailyMed contraindication sections, "
            "patient pregnancy/labs/conditions, documented allergies, and curated critical rules."
        ),
    }
