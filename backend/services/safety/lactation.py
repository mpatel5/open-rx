"""
OpenRx Module: Lactation Safety

CURATED
-------
• data/reference/contraindications/lactation_rules.json

DYNAMIC
-------
• Patient breastfeeding flag, DailyMed lactation sections, medication list
"""

from __future__ import annotations

from backend.reference_db import load_lactation_rules_catalog
from backend.services.evidence.lactmed import (
    LACTMED_ATTRIBUTION,
    fetch_lactmed_record,
    lactmed_alternatives_as_suggestions,
)
from backend.services.evidence.mothertobaby import (
    ATTRIBUTION as MOTHERTOBABY_ATTRIBUTION,
    fetch_mothertobaby_record,
)
from backend.services.optimization.therapeutic_alternatives import (
    attach_therapeutic_alternatives_to_lactation_findings,
)
from backend.services.reports.clinical_text import truncate_excerpt
from backend.services.findings.emitter import (
    emit_catalog_rule_finding,
    emit_finding,
    evidence_from_label,
    evidence_from_retrieved,
    finding_to_legacy_dict,
)
from backend.services.safety.allergies import (
    _get_label_sections_for_med,
    _normalize,
)
from backend.services.safety.contraindications import (
    _med_matches_curated_rule,
    _split_sentences,
)

LACTATION_SECTIONS = ("lactation", "warnings", "specific_populations")

LACTATION_RISK_MARKERS = (
    "contraindicated during breastfeeding",
    "contraindicated in nursing",
    "not recommended during breastfeeding",
    "not recommended in nursing",
    "avoid breastfeeding",
    "avoid use during breastfeeding",
    "discontinue breastfeeding",
    "should not be used during breastfeeding",
    "excreted into human milk",
    "present in human milk",
    "detected in human milk",
    "potential for serious adverse reactions in nursing infants",
)

LACTATION_CAUTION_MARKERS = (
    "caution should be exercised",
    "use caution",
    "monitor the infant",
    "consider alternative",
    "unknown if excreted",
    "limited data",
    "insufficient data",
)


def _active_lactation_triggers(patient: dict | None, catalog: dict) -> set[str]:
    patient = patient or {}
    if patient.get("breastfeeding"):
        return {"breastfeeding"}
    return set()


def _label_keywords(catalog: dict, trigger_id: str) -> tuple[str, ...]:
    trigger = (catalog.get("triggers") or {}).get(trigger_id) or {}
    return tuple(trigger.get("label_keywords") or [])


def _sentence_matches_lactation(sentence: str, catalog: dict, trigger_id: str) -> bool:
    lower = sentence.lower()
    keywords = _label_keywords(catalog, trigger_id)
    if keywords and not any(keyword in lower for keyword in keywords):
        return False
    return any(marker in lower for marker in LACTATION_RISK_MARKERS + LACTATION_CAUTION_MARKERS)


def _severity_from_sentence(sentence: str) -> str:
    lower = sentence.lower()
    if any(
        phrase in lower
        for phrase in (
            "contraindicated",
            "avoid breastfeeding",
            "discontinue breastfeeding",
            "serious adverse reactions",
        )
    ):
        return "high"
    if any(marker in lower for marker in LACTATION_RISK_MARKERS):
        return "moderate"
    return "low"


def _scan_label_lactation(
    med: dict,
    sections: dict,
    catalog: dict,
    active_triggers: set[str],
) -> list[dict]:
    if not sections or sections.get("error") or not active_triggers:
        return []

    drug_name = med.get("generic_name") or med.get("raw_name")
    reference_url = sections.get("_reference_url")
    findings: list[dict] = []

    for section_name in LACTATION_SECTIONS:
        texts = sections.get(section_name) or []
        if isinstance(texts, str):
            texts = [texts]
        for text in texts:
            for sentence in _split_sentences(text):
                if not _sentence_matches_lactation(sentence, catalog, "breastfeeding"):
                    continue
                recommendation = (
                    "Review lactation exposure and infant monitoring; prefer compatible alternative when available."
                )
                label_finding = emit_finding(
                    category="lactation",
                    severity=_severity_from_sentence(sentence),
                    recommendation=recommendation,
                    rationale="breastfeeding",
                    evidence=evidence_from_label(
                        source="FDA DailyMed SPL",
                        reference_url=reference_url or "",
                        citation=recommendation,
                        evidence_excerpt=truncate_excerpt(sentence),
                    ),
                    confidence="high",
                    medication=drug_name,
                    display_name=med.get("raw_name"),
                    engine="lactation",
                    match_type="label_lactation",
                    reference_url=reference_url,
                    legacy_finding_type="lactation_safety",
                    extra={
                        "matched_condition": "breastfeeding",
                        "section": section_name,
                        "label_excerpt": truncate_excerpt(sentence),
                    },
                )
                findings.append(finding_to_legacy_dict(
                    label_finding,
                    legacy_fields={
                        "raw_name": med.get("raw_name"),
                        "rxcui": med.get("rxcui"),
                        "source": "FDA DailyMed SPL",
                    },
                ))
                break
    return findings


def _overall_severity(findings: list[dict]) -> str:
    if not findings:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1}
    return max(findings, key=lambda item: priority.get(item.get("severity", "low"), 0)).get(
        "severity",
        "high",
    )


def _append_finding(findings: list[dict], seen: set[tuple], entry: dict) -> None:
    key = (
        _normalize(entry.get("medication")),
        entry.get("matched_condition"),
        entry.get("source"),
        entry.get("rule_id"),
        entry.get("match_type"),
    )
    if key in seen:
        return
    seen.add(key)
    findings.append(entry)


def check_lactation_safety(
    medications: list[dict],
    patient: dict | None = None,
    *,
    dailymed_cache: dict[str, dict] | None = None,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict:
    patient = patient or {}
    catalog = load_lactation_rules_catalog()
    active_triggers = _active_lactation_triggers(patient, catalog)

    if not active_triggers:
        return {
            "lactation_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "patient_triggers_evaluated": [],
            "coverage_note": (
                "Lactation safety checks apply when breastfeeding is documented on the patient profile."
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
        drug_name = med.get("generic_name") or med.get("raw_name")

        label_sections = _get_label_sections_for_med(
            med,
            dose_documents,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
        )
        for entry in _scan_label_lactation(med, label_sections, catalog, active_triggers):
            _append_finding(findings, seen, entry)

        lactmed = fetch_lactmed_record(drug_name)
        if lactmed:
            recommendation = lactmed.get("summary_excerpt") or lactmed.get("summary_of_use") or ""
            reference_url = lactmed.get("reference_url") or lactmed.get("database_url")
            lactmed_finding = emit_finding(
                category="lactation",
                severity=lactmed.get("severity", "moderate"),
                recommendation=recommendation,
                rationale="breastfeeding",
                evidence=evidence_from_retrieved(
                    source=LACTMED_ATTRIBUTION,
                    reference_url=reference_url or "",
                    citation=recommendation,
                    last_updated=lactmed.get("last_revision"),
                ),
                confidence="high",
                medication=drug_name,
                display_name=med.get("raw_name"),
                rule_id=f"lactmed_{_normalize(drug_name)}",
                engine="lactation",
                match_type="lactmed_record",
                reference_url=reference_url,
                legacy_finding_type="lactation_safety",
                therapeutic_alternatives=lactmed_alternatives_as_suggestions(lactmed),
                extra={
                    "matched_condition": "breastfeeding",
                    "lactmed": {
                        "last_revision": lactmed.get("last_revision"),
                        "relative_infant_dose_percent": lactmed.get("relative_infant_dose_percent"),
                        "alternate_drugs": lactmed.get("alternate_drugs"),
                        "database_url": lactmed.get("database_url"),
                    },
                },
            )
            _append_finding(findings, seen, finding_to_legacy_dict(
                lactmed_finding,
                legacy_fields={
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "source": LACTMED_ATTRIBUTION,
                },
            ))

        mothertobaby = fetch_mothertobaby_record(drug_name)
        if mothertobaby and mothertobaby.get("breastfeeding_summary"):
            recommendation = (
                mothertobaby.get("breastfeeding_excerpt")
                or mothertobaby.get("breastfeeding_summary")
            )
            reference_url = mothertobaby.get("reference_url") or mothertobaby.get("database_url")
            mtb_finding = emit_finding(
                category="lactation",
                severity=mothertobaby.get("breastfeeding_severity", "moderate"),
                recommendation=recommendation or "",
                rationale="breastfeeding",
                evidence=evidence_from_retrieved(
                    source=MOTHERTOBABY_ATTRIBUTION,
                    reference_url=reference_url or "",
                    citation=recommendation,
                    last_updated=mothertobaby.get("last_modified"),
                ),
                confidence="high",
                medication=drug_name,
                display_name=med.get("raw_name"),
                rule_id=f"mothertobaby_{_normalize(drug_name)}",
                engine="lactation",
                match_type="mothertobaby_record",
                reference_url=reference_url,
                legacy_finding_type="lactation_safety",
                extra={
                    "matched_condition": "breastfeeding",
                    "mothertobaby": {
                        "last_modified": mothertobaby.get("last_modified"),
                        "intro_excerpt": mothertobaby.get("intro_excerpt"),
                        "database_url": mothertobaby.get("database_url"),
                    },
                },
            )
            _append_finding(findings, seen, finding_to_legacy_dict(
                mtb_finding,
                legacy_fields={
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "source": MOTHERTOBABY_ATTRIBUTION,
                },
            ))

        for rule in catalog.get("rules") or []:
            trigger_id = rule.get("trigger_id")
            if trigger_id not in active_triggers:
                continue
            matched_value = _med_matches_curated_rule(med, rule)
            if not matched_value:
                continue
            _append_finding(findings, seen, emit_catalog_rule_finding(
                category="lactation",
                rule=rule,
                catalog=catalog,
                engine="lactation",
                match_type="lactation_rule",
                recommendation=rule.get("recommendation") or "",
                rationale=trigger_id,
                medication=drug_name,
                display_name=med.get("raw_name"),
                legacy_finding_type="lactation_safety",
                legacy_fields={
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "matched_condition": trigger_id,
                    "source": "Lactation safety catalog",
                    "matched_value": matched_value,
                },
                extra={
                    "matched_condition": trigger_id,
                    "matched_value": matched_value,
                },
            ))

    attach_therapeutic_alternatives_to_lactation_findings(
        findings,
        medications=medications,
        patient=patient,
    )

    return {
        "lactation_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": findings,
        "patient_triggers_evaluated": sorted(active_triggers),
        "coverage_note": (
            "Lactation safety evaluated via LactMed® (NCBI Bookshelf), MotherToBaby fact sheets, "
            "FDA DailyMed lactation sections, and curated lactation rules."
        ),
    }
