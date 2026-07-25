"""
Neutral lactation guidance detection utilities for Clinical Intelligence.

Reusable mechanics: breastfeeding context, label scan, RAG/LactMed/MotherToBaby
enrichment, duplicate suppression, consolidation, and report assembly.

The authoritative finding producer is
``backend.services.intelligence.families.lactation_guidance``.

Medication contraindication findings belong to the contraindications family.
"""

from __future__ import annotations

from backend.services.clinical.allergy_detection import (
    _get_label_sections_for_med,
    _normalize,
)
from backend.services.clinical.contraindication_detection import _split_sentences
from backend.services.clinical.lactation_context import (
    is_breastfeeding_active,
    lactation_context_snapshot,
    missing_breastfeeding_context_note,
)
from backend.services.evidence.dailymed import (
    dailymed_drug_info_url,
    normalize_dailymed_reference_url,
)
from backend.services.evidence.lactmed import (
    fetch_lactmed_record,
    lactmed_alternatives_as_suggestions,
)
from backend.services.evidence.mothertobaby import fetch_mothertobaby_record
from backend.services.evidence.reproductive_rag import retrieve_reproductive_evidence
from backend.services.findings.emitter import (
    emit_finding,
    evidence_from_label,
    evidence_from_retrieved,
    finding_to_legacy_dict,
)
from backend.services.knowledge.lactation_catalog import (
    coverage_note,
    lactmed_source_name,
    mothertobaby_source_name,
)
from backend.services.knowledge.lactation_rules import (
    BREASTFEEDING_CONTEXT_TOKENS,
    LACTATION_CAUTION_MARKERS,
    LACTATION_RISK_MARKERS,
    LACTATION_SECTIONS,
    MEDICATION_PROHIBITED_TOKENS,
    REVIEW_MARKERS,
    SOURCE_PRIORITY,
)
from backend.services.optimization.therapeutic_alternatives import (
    attach_therapeutic_alternatives_to_lactation_findings,
)
from backend.services.reports.clinical_text import truncate_excerpt

__all__ = [
    "build_lactation_report",
    "classify_guidance_scope",
    "classify_guidance_theme",
    "consolidate_lactation_findings",
    "detect_lactation_guidance",
    "finalize_lactation_report",
    "is_medication_prohibited_lactation_entry",
    "needs_review_interpretation",
]


def _dailymed_url_for_drug(drug_name: str | None, med: dict | None = None) -> str | None:
    ingredient = _normalize(
        (med or {}).get("generic_name")
        or drug_name
        or (med or {}).get("raw_name")
        or ""
    )
    if not ingredient:
        return None
    try:
        from backend.dose_rule_db import load_dose_documents

        doc = (load_dose_documents() or {}).get(ingredient) or {}
    except Exception:
        doc = {}
    return normalize_dailymed_reference_url(
        setid=doc.get("setid") or (med or {}).get("setid"),
        reference_url=doc.get("reference_url") or (med or {}).get("reference_url"),
        ingredient=ingredient,
    ) or dailymed_drug_info_url(doc.get("setid") or (med or {}).get("setid"))


def _append_dailymed_evidence(
    evidence: list,
    *,
    drug_name: str | None,
    med: dict | None = None,
    citation: str | None = None,
) -> list:
    url = _dailymed_url_for_drug(drug_name, med)
    if not url:
        return evidence
    existing = {
        str(item.reference_url or "").lower()
        for item in evidence
        if getattr(item, "reference_url", None)
    }
    if url.lower() in existing:
        return evidence
    return list(evidence) + evidence_from_label(
        source="FDA DailyMed",
        reference_url=url,
        citation=citation,
        evidence_excerpt=citation,
    )


def _sentence_matches_lactation(sentence: str) -> bool:
    lower = sentence.lower()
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


def _severity_from_text(text: str) -> str:
    return _severity_from_sentence(text or "")


def _scan_label_lactation(med: dict, sections: dict) -> list[dict]:
    if not sections or sections.get("error"):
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
                if not _sentence_matches_lactation(sentence):
                    continue
                recommendation = (
                    "Review lactation exposure and infant monitoring; "
                    "prefer compatible alternative when available."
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


def is_medication_prohibited_lactation_entry(entry: dict) -> bool:
    """Absolute medication contraindication without breastfeeding-management context."""
    text = " ".join(
        str(entry.get(key) or "")
        for key in ("recommendation", "label_excerpt")
    ).lower()
    if any(token in text for token in BREASTFEEDING_CONTEXT_TOKENS):
        return False
    return any(token in text for token in MEDICATION_PROHIBITED_TOKENS)


def classify_guidance_theme(entry: dict) -> str:
    blob = " ".join(
        str(entry.get(key) or "")
        for key in ("recommendation", "label_excerpt")
    ).lower()
    lactmed = entry.get("lactmed") or {}
    if isinstance(lactmed, dict):
        blob = f"{blob} {lactmed.get('summary_of_use') or ''} {lactmed.get('summary_excerpt') or ''}".lower()

    if any(token in blob for token in ("interrupt breast", "temporarily discontinue breast", "pause breast")):
        return "interrupt_breastfeeding"
    if any(token in blob for token in ("avoid breast", "discontinue breast", "not breastfeed")):
        return "avoid_breastfeeding"
    if "milk supply" in blob:
        return "monitor_milk_supply"
    if any(token in blob for token in ("monitor the infant", "monitor infant", "observe the infant", "watch the infant")):
        return "monitor_infant"
    if any(token in blob for token in ("before breast", "after breast", "timing", "feed", "nursing")):
        return "timing_feeds"
    if any(token in blob for token in ("monitor", "caution", "limited data", "insufficient data")):
        return "monitor_general"
    return "general_review"


def classify_guidance_scope(entry: dict) -> str:
    if is_medication_prohibited_lactation_entry(entry):
        return "medication_prohibited"
    return "breastfeeding_management"


def needs_review_interpretation(entry: dict) -> bool:
    text = (entry.get("recommendation") or "").lower()
    if any(marker in text for marker in REVIEW_MARKERS):
        return True
    if entry.get("match_type") == "label_lactation" and not entry.get("lactmed") and len(text) < 140:
        return True
    return False


def _severity_rank(severity: str | None) -> int:
    return {"high": 3, "moderate": 2, "low": 1}.get(str(severity or "low"), 1)


def _source_rank(match_type: str | None) -> int:
    return SOURCE_PRIORITY.get(str(match_type or ""), 0)


def _filter_lactation_entries(entries: list[dict]) -> list[dict]:
    return [
        entry
        for entry in entries
        if classify_guidance_scope(entry) != "medication_prohibited"
    ]


def _merge_supporting_sources(items: list[dict]) -> list[dict]:
    sources: list[dict] = []
    seen: set[tuple] = set()
    for item in items:
        key = (
            item.get("match_type"),
            item.get("rule_id"),
            item.get("source"),
        )
        if key in seen:
            continue
        seen.add(key)
        sources.append({
            "match_type": item.get("match_type"),
            "source": item.get("source"),
            "rule_id": item.get("rule_id"),
            "reference_url": item.get("reference_url"),
        })
    return sources


def consolidate_lactation_findings(entries: list[dict]) -> list[dict]:
    """Merge same medication + guidance theme from multiple sources into one finding."""
    filtered = _filter_lactation_entries(entries)
    grouped: dict[tuple[str, str], list[dict]] = {}
    for entry in filtered:
        med = _normalize(entry.get("medication"))
        theme = classify_guidance_theme(entry)
        grouped.setdefault((med, theme), []).append(entry)

    consolidated: list[dict] = []
    for items in grouped.values():
        if len(items) == 1:
            consolidated.append(items[0])
            continue
        primary = max(
            items,
            key=lambda item: (_source_rank(item.get("match_type")), _severity_rank(item.get("severity"))),
        )
        merged = dict(primary)
        merged["supporting_sources"] = _merge_supporting_sources(items)
        merged["primary_source"] = primary.get("match_type")
        merged["guidance_theme"] = classify_guidance_theme(primary)
        consolidated.append(merged)
    return consolidated


def finalize_lactation_report(report: dict) -> dict:
    findings = consolidate_lactation_findings(list(report.get("findings") or []))
    return {
        **report,
        "findings": findings,
        "lactation_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "patient_context": lactation_context_snapshot(report.get("patient") or {}),
    }


def detect_lactation_guidance(
    medications: list[dict],
    patient: dict | None = None,
    *,
    dailymed_cache: dict[str, dict] | None = None,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict:
    """Detect lactation guidance entries from knowledge sources (no CI findings)."""
    patient = patient or {}

    if not is_breastfeeding_active(patient):
        return {
            "lactation_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "patient_triggers_evaluated": [],
            "coverage_note": missing_breastfeeding_context_note(patient) or "",
            "patient_context": lactation_context_snapshot(patient),
        }

    dose_documents = None
    try:
        from backend.dose_rule_db import load_dose_documents

        dose_documents = load_dose_documents()
    except Exception:
        dose_documents = None

    findings: list[dict] = []
    seen: set[tuple] = set()
    lactmed_attr = lactmed_source_name()
    mtb_attr = mothertobaby_source_name()

    for med in medications:
        if med.get("status") != "found":
            continue
        drug_name = med.get("generic_name") or med.get("raw_name")

        rag = retrieve_reproductive_evidence(drug_name, topic="breastfeeding")
        if rag and rag.get("reference_url") and rag.get("excerpt"):
            recommendation = rag.get("excerpt") or ""
            reference_url = rag.get("reference_url")
            source = rag.get("source") or "Guideline evidence"
            rag_finding = emit_finding(
                category="lactation",
                severity=_severity_from_text(recommendation),
                recommendation=recommendation,
                rationale="breastfeeding",
                evidence=evidence_from_retrieved(
                    source=source,
                    reference_url=reference_url or "",
                    citation=recommendation,
                ),
                confidence="high",
                medication=drug_name,
                display_name=med.get("raw_name"),
                rule_id=f"rag_lactation_{_normalize(drug_name)}",
                engine="lactation",
                match_type="guideline_rag",
                reference_url=reference_url,
                legacy_finding_type="lactation_safety",
                extra={
                    "matched_condition": "breastfeeding",
                    "rag": {
                        "document_title": rag.get("document_title"),
                        "similarity": rag.get("similarity"),
                        "guideline_id": rag.get("guideline_id"),
                    },
                },
            )
            _append_finding(findings, seen, finding_to_legacy_dict(
                rag_finding,
                legacy_fields={
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "source": source,
                    "reference_url": reference_url,
                },
            ))

        label_sections = _get_label_sections_for_med(
            med,
            dose_documents,
            dailymed_cache=dailymed_cache,
            label_sections_cache=label_sections_cache,
        )
        for entry in _scan_label_lactation(med, label_sections):
            _append_finding(findings, seen, entry)

        lactmed = fetch_lactmed_record(drug_name)
        if lactmed:
            recommendation = lactmed.get("summary_excerpt") or lactmed.get("summary_of_use") or ""
            reference_url = lactmed.get("reference_url") or lactmed.get("database_url")
            evidence = evidence_from_retrieved(
                source=lactmed_attr,
                reference_url=reference_url or "",
                citation=recommendation,
                last_updated=lactmed.get("last_revision"),
            )
            evidence = _append_dailymed_evidence(
                evidence,
                drug_name=drug_name,
                med=med,
                citation=recommendation,
            )
            lactmed_finding = emit_finding(
                category="lactation",
                severity=lactmed.get("severity", "moderate"),
                recommendation=recommendation,
                rationale="breastfeeding",
                evidence=evidence,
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
                    "source": lactmed_attr,
                },
            ))

        mothertobaby = fetch_mothertobaby_record(drug_name)
        if mothertobaby and mothertobaby.get("breastfeeding_summary"):
            recommendation = (
                mothertobaby.get("breastfeeding_excerpt")
                or mothertobaby.get("breastfeeding_summary")
            )
            reference_url = mothertobaby.get("reference_url") or mothertobaby.get("database_url")
            evidence = evidence_from_retrieved(
                source=mtb_attr,
                reference_url=reference_url or "",
                citation=recommendation,
                last_updated=mothertobaby.get("last_modified"),
            )
            evidence = _append_dailymed_evidence(
                evidence,
                drug_name=drug_name,
                med=med,
                citation=recommendation,
            )
            mtb_finding = emit_finding(
                category="lactation",
                severity=mothertobaby.get("breastfeeding_severity", "moderate"),
                recommendation=recommendation or "",
                rationale="breastfeeding",
                evidence=evidence,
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
                    "source": mtb_attr,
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
        "patient_triggers_evaluated": ["breastfeeding"],
        "coverage_note": coverage_note(),
        "patient": patient,
        "patient_context": lactation_context_snapshot(patient),
    }


def build_lactation_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    dailymed_cache: dict[str, dict] | None = None,
    label_sections_cache: dict[str, dict] | None = None,
) -> dict:
    """Assemble consolidated lactation report dict for CI and report consumers."""
    raw = detect_lactation_guidance(
        medications,
        patient,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    finalized = finalize_lactation_report(raw)
    patient = finalized.pop("patient", patient)
    return finalized
