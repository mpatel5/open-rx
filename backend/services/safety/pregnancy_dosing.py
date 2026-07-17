"""
OpenRx Module: Pregnancy Safety

RETRIEVED
---------
• Guideline RAG (MotherToBaby / DailyMed) when indexed
• Live MotherToBaby fact sheets (WordPress API)
• Local DailyMed dose-document pregnancy text as last-resort fallback

NOTE
----
No curated pregnancy dosing catalog. Patient-facing Source links point at
retrieved MotherToBaby or DailyMed pages.
"""

from __future__ import annotations

from backend.services.evidence.dailymed import dailymed_drug_info_url, normalize_dailymed_reference_url
from backend.services.evidence.mothertobaby import (
    ATTRIBUTION as MOTHERTOBABY_ATTRIBUTION,
    fetch_mothertobaby_record,
    lookup_mothertobaby_sheet,
)
from backend.services.evidence.reproductive_rag import retrieve_reproductive_evidence
from backend.services.findings.emitter import (
    emit_finding,
    evidence_from_label,
    evidence_from_retrieved,
    finding_to_legacy_dict,
)
from backend.services.optimization.therapeutic_alternatives import (
    attach_therapeutic_alternatives_to_pregnancy_dose_findings,
)
from backend.services.reports.clinical_text import truncate_excerpt
from backend.services.safety.allergies import _normalize
from backend.services.safety.contraindications import _pregnancy_applicable


FACT_SHEETS_INDEX = "https://mothertobaby.org/fact-sheets/"

_PREGNANCY_MARKERS = (
    "pregnan",
    "teratogen",
    "fetal",
    "embryo",
    "birth defect",
    "abortifacient",
    "reproductive potential",
)


def _dailymed_url_for_drug(drug_name: str | None, med: dict | None = None) -> str | None:
    """Resolve a drug-specific DailyMed drugInfo URL from local dose docs."""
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
    """Add FDA DailyMed link alongside MotherToBaby / RAG evidence when available."""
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


def _overall_severity(findings: list[dict]) -> str:
    if not findings:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1}
    return max(findings, key=lambda item: priority.get(item.get("severity", "low"), 0)).get(
        "severity",
        "high",
    )


def _severity_from_text(text: str) -> str:
    lower = (text or "").lower()
    if any(
        phrase in lower
        for phrase in (
            "contraindicated",
            "should not be used during pregnancy",
            "avoid use during pregnancy",
            "do not use during pregnancy",
            "not recommended in pregnancy",
            "not recommended during pregnancy",
            "abortifacient",
            "teratogen",
        )
    ):
        return "high"
    if any(
        phrase in lower
        for phrase in (
            "birth defects",
            "miscarriage",
            "serious adverse",
            "withdrawal",
            "monitor",
            "verify pregnancy",
        )
    ):
        return "moderate"
    if "not known" in lower or "unlikely to increase" in lower:
        return "low"
    return "moderate"


def _mothertobaby_url(drug_name: str | None, record: dict | None = None) -> str | None:
    sheet = lookup_mothertobaby_sheet(drug_name or "")
    if sheet and sheet.get("url"):
        return str(sheet["url"])
    if record:
        return record.get("reference_url") or record.get("database_url")
    return None


def _dailymed_pregnancy_fallback(med: dict, drug_name: str) -> dict | None:
    """Use local DailyMed dose text when RAG + MotherToBaby are unavailable."""
    ingredient = _normalize(drug_name)
    if not ingredient:
        return None
    try:
        from backend.dose_rule_db import load_dose_documents

        doc = (load_dose_documents() or {}).get(ingredient) or {}
    except Exception:
        doc = {}

    chunks: list[str] = []
    sections = doc.get("label_sections") if isinstance(doc.get("label_sections"), dict) else {}
    for key in ("pregnancy", "contraindications", "boxed_warning", "warnings", "specific_populations"):
        value = sections.get(key)
        if isinstance(value, list):
            chunks.extend(str(part) for part in value if part)
        elif value:
            chunks.append(str(value))
    if doc.get("dosing_excerpt"):
        chunks.append(str(doc["dosing_excerpt"]))

    text = " ".join(chunks)
    lower = text.lower()
    if not any(marker in lower for marker in _PREGNANCY_MARKERS):
        return None

    # Prefer the sentence/window that mentions pregnancy.
    excerpt = truncate_excerpt(text, max_length=420)
    for marker in _PREGNANCY_MARKERS:
        idx = lower.find(marker)
        if idx >= 0:
            start = max(0, idx - 80)
            excerpt = truncate_excerpt(text[start:start + 420], max_length=420)
            break

    reference_url = normalize_dailymed_reference_url(
        setid=doc.get("setid"),
        reference_url=doc.get("reference_url"),
        ingredient=ingredient,
    ) or dailymed_drug_info_url(doc.get("setid"))

    mothertobaby_url = _mothertobaby_url(drug_name)
    evidence = evidence_from_label(
        source="FDA DailyMed",
        reference_url=reference_url or "",
        citation=excerpt,
        evidence_excerpt=excerpt,
    )
    # Prefer the MotherToBaby sheet as the patient-facing discussion link when known.
    primary_url = mothertobaby_url or reference_url
    if mothertobaby_url and mothertobaby_url != reference_url:
        evidence = evidence_from_retrieved(
            source=MOTHERTOBABY_ATTRIBUTION,
            reference_url=mothertobaby_url,
            citation=excerpt,
        ) + evidence

    finding = emit_finding(
        category="pregnancy",
        severity=_severity_from_text(excerpt),
        recommendation=excerpt,
        rationale="pregnancy",
        evidence=evidence,
        confidence="medium",
        medication=drug_name,
        display_name=med.get("raw_name"),
        rule_id=f"dailymed_pregnancy_{ingredient}",
        engine="pregnancy_dosing",
        match_type="dailymed_pregnancy",
        reference_url=primary_url,
        legacy_finding_type="pregnancy_safety",
        extra={
            "matched_condition": "pregnancy",
            "dailymed": {
                "setid": doc.get("setid"),
                "database_url": reference_url,
            },
            "mothertobaby": {"database_url": mothertobaby_url} if mothertobaby_url else None,
        },
    )
    return finding_to_legacy_dict(
        finding,
        legacy_fields={
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "source": "MotherToBaby" if mothertobaby_url else "FDA DailyMed",
            "reference_url": primary_url,
        },
    )


def _finding_from_rag(med: dict, drug_name: str, rag: dict) -> dict:
    recommendation = rag.get("excerpt") or rag.get("text") or ""
    reference_url = rag.get("reference_url") or FACT_SHEETS_INDEX
    source = rag.get("source") or "Guideline evidence"
    evidence = evidence_from_retrieved(
        source=source,
        reference_url=reference_url,
        citation=recommendation,
    )
    evidence = _append_dailymed_evidence(
        evidence,
        drug_name=drug_name,
        med=med,
        citation=recommendation,
    )
    # If RAG hit DailyMed, also attach MotherToBaby sheet URL when known.
    mtb_url = _mothertobaby_url(drug_name)
    if mtb_url and mtb_url.lower() != str(reference_url or "").lower():
        if not any(
            str(getattr(item, "reference_url", "") or "").lower() == mtb_url.lower()
            for item in evidence
        ):
            evidence = evidence_from_retrieved(
                source=MOTHERTOBABY_ATTRIBUTION,
                reference_url=mtb_url,
                citation=recommendation,
            ) + evidence
    finding = emit_finding(
        category="pregnancy",
        severity=_severity_from_text(recommendation),
        recommendation=recommendation,
        rationale="pregnancy",
        evidence=evidence,
        confidence="high",
        medication=drug_name,
        display_name=med.get("raw_name"),
        rule_id=f"rag_pregnancy_{_normalize(drug_name)}",
        engine="pregnancy_dosing",
        match_type="guideline_rag",
        reference_url=reference_url,
        legacy_finding_type="pregnancy_safety",
        extra={
            "matched_condition": "pregnancy",
            "rag": {
                "document_title": rag.get("document_title"),
                "similarity": rag.get("similarity"),
                "guideline_id": rag.get("guideline_id"),
            },
        },
    )
    return finding_to_legacy_dict(
        finding,
        legacy_fields={
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "source": source,
            "reference_url": reference_url,
        },
    )


def _finding_from_mothertobaby(med: dict, drug_name: str, mothertobaby: dict) -> dict:
    recommendation = (
        mothertobaby.get("pregnancy_excerpt")
        or mothertobaby.get("pregnancy_summary")
        or ""
    )
    reference_url = (
        _mothertobaby_url(drug_name, mothertobaby)
        or mothertobaby.get("reference_url")
        or mothertobaby.get("database_url")
        or FACT_SHEETS_INDEX
    )
    evidence = evidence_from_retrieved(
        source=MOTHERTOBABY_ATTRIBUTION,
        reference_url=reference_url,
        citation=recommendation,
        last_updated=mothertobaby.get("last_modified"),
    )
    evidence = _append_dailymed_evidence(
        evidence,
        drug_name=drug_name,
        med=med,
        citation=recommendation,
    )
    dailymed_url = _dailymed_url_for_drug(drug_name, med)
    finding = emit_finding(
        category="pregnancy",
        severity=mothertobaby.get("pregnancy_severity", "moderate"),
        recommendation=recommendation,
        rationale="pregnancy",
        evidence=evidence,
        confidence="high",
        medication=drug_name,
        display_name=med.get("raw_name"),
        rule_id=f"mothertobaby_{_normalize(drug_name)}",
        engine="pregnancy_dosing",
        match_type="mothertobaby_record",
        reference_url=reference_url,
        legacy_finding_type="pregnancy_safety",
        extra={
            "matched_condition": "pregnancy",
            "mothertobaby": {
                "last_modified": mothertobaby.get("last_modified"),
                "intro_excerpt": mothertobaby.get("intro_excerpt"),
                "database_url": reference_url,
            },
            "dailymed": {"database_url": dailymed_url} if dailymed_url else None,
        },
    )
    return finding_to_legacy_dict(
        finding,
        legacy_fields={
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "source": "MotherToBaby",
            "reference_url": reference_url,
        },
    )


def check_pregnancy_dosing(
    medications: list[dict],
    patient: dict | None = None,
) -> dict:
    patient = patient or {}

    if not _pregnancy_applicable(patient):
        return {
            "pregnancy_dose_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "patient_triggers_evaluated": [],
            "coverage_note": (
                "Pregnancy safety checks apply when pregnancy is documented on the patient profile."
            ),
        }

    findings: list[dict] = []
    for med in medications:
        if med.get("status") != "found":
            continue
        drug_name = med.get("generic_name") or med.get("raw_name")

        rag = retrieve_reproductive_evidence(drug_name, topic="pregnancy")
        if rag and rag.get("reference_url") and rag.get("excerpt"):
            findings.append(_finding_from_rag(med, drug_name, rag))
            continue

        mothertobaby = fetch_mothertobaby_record(drug_name)
        if mothertobaby and mothertobaby.get("pregnancy_summary"):
            findings.append(_finding_from_mothertobaby(med, drug_name, mothertobaby))
            continue

        dailymed = _dailymed_pregnancy_fallback(med, drug_name)
        if dailymed:
            findings.append(dailymed)

    attach_therapeutic_alternatives_to_pregnancy_dose_findings(
        findings,
        medications=medications,
        patient=patient,
    )

    return {
        "pregnancy_dose_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": findings,
        "patient_triggers_evaluated": ["pregnancy"],
        "pregnancy_trimester": patient.get("pregnancy_trimester"),
        "coverage_note": (
            "Pregnancy safety evaluated via retrieved MotherToBaby / DailyMed evidence "
            "(RAG when indexed; live MotherToBaby or local DailyMed otherwise)."
        ),
    }
