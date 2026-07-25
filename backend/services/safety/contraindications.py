"""
OpenRx Module: Contraindications

HARDCODED
----------
• Trigger evaluation and label sentence matching heuristics
• CONTRAINDICATION_MARKERS and label keyword lists

CURATED
-------
• data/reference/contraindications/critical_contraindication_rules.json

DYNAMIC
-------
• DailyMed / openFDA contraindication and boxed-warning sections
• Patient pregnancy, labs, conditions, documented allergies
• RxNorm ingredient and drug-class resolution

NOT ENABLED
-----------
• Guideline-derived contraindications (society bundles not loaded)
"""

from __future__ import annotations

import re

from backend.models.finding import DEFAULT_REFERENCE_URL
from backend.services.findings.emitter import (
    emit_catalog_rule_finding,
    emit_finding,
    evidence_from_label,
    finding_to_legacy_dict,
)
from backend.services.reports.clinical_text import truncate_excerpt
from backend.reference_db import load_contraindication_critical_catalog
from backend.services.clinical.allergy_detection import (
    _build_allergy_profile,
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


def _trigger_display(catalog: dict, trigger_id: str) -> str:
    trigger = _trigger_definitions(catalog).get(trigger_id) or {}
    if trigger.get("description"):
        return str(trigger["description"])
    return trigger_id.replace("_", " ".title())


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
    triggers = _trigger_definitions(catalog)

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
    keywords = _label_keywords(catalog, trigger_id)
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
    return _trigger_recommendation(catalog, trigger_id)


def _evidence_source_label(source: str, match_type: str) -> str:
    lower = (source or "").lower()
    if match_type == "curated_rule":
        # Never attribute curated catalog rules to Lexicomp / pharmacist-curated.
        if "dailymed" in lower or "fda" in lower:
            return "FDA DailyMed"
        if any(token in lower for token in ("lexicomp", "pharmacist", "uptodate")):
            return "FDA DailyMed"
        return source or "OpenRx structured clinical rule"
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
            default_summary = _trigger_recommendation(catalog, condition)
            if condition not in (_trigger_definitions(catalog) or {}):
                default_summary = entry.get("recommendation") or default_summary
            grouped[key] = {
                "medication": medication,
                "raw_name": entry.get("raw_name"),
                "rxcui": entry.get("rxcui"),
                "matched_condition": condition,
                "trigger_display": _trigger_display(catalog, condition),
                "severity": entry.get("severity", "high"),
                "summary": entry.get("recommendation") or default_summary,
                "recommendation": entry.get("recommendation") or default_summary,
                "confidence": "high",
                "evidence": [],
                "raw_excerpts": [],
            }

        merged = grouped[key]
        entry_severity = entry.get("severity", "high")
        if severity_rank.get(entry_severity, 0) > severity_rank.get(merged.get("severity", "high"), 0):
            merged["severity"] = entry_severity

        if entry.get("recommendation"):
            if match_type == "curated_rule":
                merged["summary"] = entry["recommendation"]
                merged["recommendation"] = entry["recommendation"]
            elif match_type == "label_contraindication" and not any(
                item.get("type") == "curated_rule" for item in merged["evidence"]
            ):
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


def _emit_curated_contraindication(
    med: dict,
    rule: dict,
    catalog: dict,
    trigger_id: str,
    matched_value: str,
) -> dict:
    drug_name = med.get("generic_name") or med.get("raw_name")
    category = _contraindication_category(trigger_id)
    recommendation = rule.get("recommendation") or _trigger_recommendation(catalog, trigger_id)
    return emit_catalog_rule_finding(
        category=category,
        rule=rule,
        catalog=catalog,
        engine="contraindications",
        match_type="curated_rule",
        recommendation=recommendation,
        rationale=_trigger_display(catalog, trigger_id),
        medication=drug_name,
        display_name=med.get("raw_name"),
        legacy_finding_type="contraindication" if category == "contraindication" else "pregnancy_safety",
        legacy_fields={
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "matched_condition": trigger_id,
            "matched_value": matched_value,
            "source": "Critical contraindication catalog",
            "trigger_display": _trigger_display(catalog, trigger_id),
        },
        extra={"matched_condition": trigger_id, "matched_value": matched_value},
    )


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
        rationale=_trigger_display(catalog, trigger_id),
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
            "trigger_display": _trigger_display(catalog, trigger_id),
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


def _ingredient_matches_keywords(med: dict, keywords: list[str]) -> str | None:
    normalized_keywords = {_normalize(keyword) for keyword in keywords if keyword}
    for ingredient in _get_ingredients(med):
        if ingredient in normalized_keywords:
            return ingredient
        for keyword in normalized_keywords:
            if keyword in ingredient or ingredient in keyword:
                return ingredient
    return None


def _get_drug_classes(med: dict) -> set[str]:
    """RxNorm class tags for curated contraindication rule matching (not allergy)."""
    classes = med.get("related_concepts") or med.get("drug_classes") or []
    return {_normalize(item) for item in classes if item}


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
    from backend.services.normalization.rxcui_match import rxcui_intersects

    # RxCUI-first: definitive ingredient-identity match on enriched rules;
    # falls through to keyword/class matching when RxCUI data is absent.
    if rxcui_intersects(rule.get("ingredient_rxcuis"), med):
        return _normalize(med.get("generic_name") or med.get("raw_name") or "") or "ingredient rxcui"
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


def _scan_allergy_contraindications(
    med: dict,
    sections: dict,
    allergies: list[str | dict],
    medications: list[dict],
    catalog: dict,
) -> list[dict]:
    if not allergies or not sections or sections.get("error"):
        return []

    drug_name = med.get("generic_name") or med.get("raw_name")
    reference_url = sections.get("_reference_url")
    findings: list[dict] = []
    profiles = [_build_allergy_profile(allergy, medications) for allergy in allergies]

    for profile in profiles:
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
                    findings.append(_emit_label_contraindication({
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
                    }, catalog))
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
        findings.append(_emit_curated_contraindication(med, rule, catalog, trigger_id, matched_value))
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

        # Allergy × medication findings are owned by clinical intelligence allergy family
        # (DailyMed primary + MedlinePlus supporting). Do not twin them here as
        # label_hypersensitivity contraindications.

        for entry in _evaluate_curated_rules(med, active_triggers, catalog):
            _append_finding(findings, seen, entry)

    findings = _merge_contraindication_findings(findings, catalog)

    return {
        "contraindication_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "contraindications": findings,
        "patient_triggers_evaluated": sorted(active_triggers),
        "coverage_note": (
            "Contraindications evaluated via FDA DailyMed contraindication sections, "
            "patient pregnancy/labs/conditions, and curated critical rules. "
            "Documented allergy conflicts are evaluated separately by the allergy module."
        ),
    }
