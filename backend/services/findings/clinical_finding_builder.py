"""Build canonical ClinicalFinding objects from pipeline output."""

from __future__ import annotations

import re
import uuid
from typing import Any

from backend.models.clinical_contract import (
    ClinicalEvidence,
    ClinicalFinding,
    ClinicalRecommendation,
    ClinicalSourceType,
    PatientFactReference,
    ProvenanceStatus,
)
from backend.services.findings.recommendation_wording import (
    build_clinician_prompt,
    infer_recommendation_type,
)
from backend.services.findings.source_strength_policy import map_source_strength_to_severity
from backend.services.reports.evidence_provenance import classify_evidence_item


def _normalize_severity(entry: dict) -> str | None:
    source_language = (
        entry.get("source_language")
        or entry.get("clinical_reason")
        or entry.get("recommendation")
        or ""
    )
    return map_source_strength_to_severity(
        entry.get("source_strength") or entry.get("sourceStrength"),
        fallback_severity=entry.get("severity") or entry.get("priority"),
        source_language=source_language,
    )


def _infer_source_type(item: dict) -> ClinicalSourceType:
    classified = classify_evidence_item(item)
    kind = classified.get("kind") or ""
    source = (item.get("source") or "").lower()
    url = (item.get("reference_url") or item.get("url") or "").lower()

    if "medline" in source:
        return "medlineplus"
    if kind == "society_guideline" or "guideline" in source:
        return "guideline_rag"
    if kind == "fda_dailymed" or "dailymed" in url or "openfda" in url or "fda" in source:
        return "dailymed_label"
    if "guideline" in url or "heart.org" in url or "diabetes.org" in url:
        return "guideline_rag"
    return "dailymed_label"


def _build_clinical_evidence(
    item: dict,
    *,
    finding_id: str,
    index: int,
) -> ClinicalEvidence:
    excerpt = (
        item.get("evidence_excerpt")
        or item.get("citation")
        or item.get("excerpt_display")
        or item.get("summary")
        or ""
    )
    source_type = _infer_source_type(item)
    source_title = (item.get("source") or item.get("document_title") or "Clinical source").strip()
    return ClinicalEvidence(
        id=f"ev_{finding_id}_{index}",
        sourceType=source_type,
        sourceTitle=source_title,
        excerpt=str(excerpt).strip(),
        organization=item.get("organization"),
        sectionTitle=item.get("section"),
        canonicalUrl=item.get("reference_url") or item.get("url"),
        documentVersion=item.get("document_version") or item.get("last_reviewed"),
        retrievedAt=item.get("retrieved_at") or item.get("last_updated"),
        chunkId=item.get("chunk_id"),
        labelSetId=item.get("label_set_id"),
        labelVersion=item.get("label_version"),
    )


def _patient_facts_from_entry(entry: dict, patient: dict | None) -> list[PatientFactReference]:
    facts: list[PatientFactReference] = []
    patient = patient or {}
    labs = patient.get("labs") or {}

    medication = entry.get("display_name") or entry.get("medication")
    if medication:
        facts.append(PatientFactReference(
            type="medication",
            id=f"med:{_slug(medication)}",
            displayName=str(medication),
        ))

    reason = str(entry.get("clinical_reason") or entry.get("rationale") or "")
    egfr_match = re.search(r"egfr\s*[<>=]?\s*(\d+(?:\.\d+)?)", reason, re.I)
    if egfr_match:
        facts.append(PatientFactReference(
            type="lab",
            id="lab:egfr",
            displayName="eGFR",
            observedValue=egfr_match.group(1),
        ))
    elif labs.get("egfr") is not None:
        facts.append(PatientFactReference(
            type="lab",
            id="lab:egfr",
            displayName="eGFR",
            observedValue=str(labs["egfr"]),
        ))

    potassium = (entry.get("patient_labs") or {}).get("potassium")
    if potassium is None:
        potassium = labs.get("potassium")
    if potassium is not None:
        facts.append(PatientFactReference(
            type="lab",
            id="lab:potassium",
            displayName="Potassium",
            observedValue=str(potassium),
        ))

    allergy = entry.get("allergy")
    if allergy:
        facts.append(PatientFactReference(
            type="allergy",
            id=f"allergy:{_slug(allergy)}",
            displayName=str(allergy),
        ))

    matched_condition = entry.get("matched_condition")
    if matched_condition:
        facts.append(PatientFactReference(
            type="diagnosis",
            id=f"dx:{_slug(matched_condition)}",
            displayName=str(matched_condition).replace("_", " "),
        ))

    for condition in patient.get("conditions") or []:
        if not condition:
            continue
        facts.append(PatientFactReference(
            type="diagnosis",
            id=f"dx:{_slug(condition)}",
            displayName=str(condition),
        ))
        break

    if patient.get("age") is not None:
        facts.append(PatientFactReference(
            type="demographic",
            id="demo:age",
            displayName="Age",
            observedValue=str(patient["age"]),
        ))

    # Deduplicate by id while preserving order.
    seen: set[str] = set()
    unique: list[PatientFactReference] = []
    for fact in facts:
        if fact.id in seen:
            continue
        seen.add(fact.id)
        unique.append(fact)
    return unique


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_") or "unknown"


def _source_action_from_entry(entry: dict) -> str:
    for key in ("source_language", "source_action", "label_excerpt"):
        text = entry.get(key)
        if text:
            return str(text).strip()
    recommendation = entry.get("recommendation") or ""
    if recommendation:
        return str(recommendation).strip()
    return str(entry.get("clinical_reason") or entry.get("rationale") or "Review clinical guidance.")


def _patient_application_from_entry(entry: dict, patient_facts: list[PatientFactReference]) -> str:
    reason = (entry.get("clinical_reason") or entry.get("rationale") or "").strip()
    if reason:
        return reason.rstrip(".")
    if patient_facts:
        labels = ", ".join(fact.displayName for fact in patient_facts[:3])
        return f"the relevant patient context includes {labels}"
    return "relevant patient data are present"


def _source_agreement(entry: dict) -> tuple[str, str | None]:
    if entry.get("source_agreement") == "conflicting" or entry.get("has_conflict"):
        note = entry.get("conflict_note") or entry.get("conflictNote")
        return "conflicting", note
    for item in entry.get("evidence") or []:
        if item.get("conflicts_with") or item.get("conflicting"):
            return "conflicting", item.get("conflict_note")
    return "consistent", None


def _catalog_entry_to_clinical_finding(
    entry: dict,
    *,
    analysis_id: str,
    rank: int,
    patient: dict | None,
    severity: str,
) -> ClinicalFinding:
    finding_id = str(entry.get("finding_id") or entry.get("id") or uuid.uuid4())
    patient_facts = _patient_facts_from_entry(entry, patient)
    evidence_items = [
        _build_clinical_evidence(item, finding_id=finding_id, index=index)
        for index, item in enumerate(entry.get("evidence") or [])
        if isinstance(item, dict)
    ]
    if not evidence_items and entry.get("reference_url"):
        evidence_items.append(_build_clinical_evidence(
            {
                "source": entry.get("source") or "FDA DailyMed",
                "reference_url": entry.get("reference_url"),
                "citation": entry.get("recommendation") or entry.get("clinical_reason"),
            },
            finding_id=finding_id,
            index=0,
        ))

    source_action = _source_action_from_entry(entry)
    patient_application = _patient_application_from_entry(entry, patient_facts)
    clinician_prompt = build_clinician_prompt(source_action, patient_application)
    evidence_ids = [item.id for item in evidence_items]
    fact_ids = [fact.id for fact in patient_facts]

    recommendation = ClinicalRecommendation(
        id=f"rec_{finding_id}",
        sourceAction=source_action,
        patientApplication=patient_application,
        clinicianPrompt=clinician_prompt,
        supportingEvidenceIds=evidence_ids,
        triggeringPatientFactIds=fact_ids,
        recommendationType=infer_recommendation_type(source_action),  # type: ignore[arg-type]
    )

    agreement, conflict_note = _source_agreement(entry)
    title = (
        entry.get("headline")
        or entry.get("pair_label")
        or entry.get("display_name")
        or entry.get("medication")
        or "Clinical finding"
    )
    summary = (
        entry.get("clinical_reason")
        or entry.get("rationale")
        or entry.get("recommendation")
        or ""
    )
    summary = str(summary).strip()
    if len(summary) > 160:
        summary = summary[:157] + "..."

    finding = ClinicalFinding(
        id=finding_id,
        analysisId=analysis_id,
        rank=rank,
        severity=severity,  # type: ignore[arg-type]
        category=str(entry.get("category") or entry.get("finding_type") or "safety"),
        title=str(title),
        summary=summary or str(title),
        reason=str(entry.get("clinical_reason") or entry.get("rationale") or summary),
        recommendation=recommendation,
        patientFacts=patient_facts,
        evidence=evidence_items,
        provenanceStatus="verified",
        sourceAgreement=agreement,  # type: ignore[arg-type]
        conflictNote=conflict_note,
        structuredCriterionId=entry.get("structured_criterion_id"),
    )
    return finding


def build_clinical_findings_from_pipeline(
    result: dict,
    *,
    analysis_id: str,
) -> list[ClinicalFinding]:
    """Convert findings_catalog entries to ranked ClinicalFinding objects."""
    catalog = result.get("findings_catalog") or {}
    patient = result.get("patient") or {}
    entries: list[dict[str, Any]] = []

    if isinstance(catalog, dict):
        entries = [entry for entry in catalog.values() if isinstance(entry, dict)]
    elif isinstance(catalog, list):
        entries = [entry for entry in catalog if isinstance(entry, dict)]

    severity_rank = {"high": 3, "medium": 2, "low": 1}

    def sort_key(entry: dict) -> tuple[int, str]:
        sev = _normalize_severity(entry)
        rank = severity_rank.get(sev or "", 0)
        return (rank, str(entry.get("finding_id") or ""))

    entries.sort(key=sort_key, reverse=True)

    findings: list[ClinicalFinding] = []
    for index, entry in enumerate(entries, start=1):
        severity = _normalize_severity(entry)
        if severity is None:
            continue
        findings.append(_catalog_entry_to_clinical_finding(
            entry,
            analysis_id=analysis_id,
            rank=index,
            patient=patient,
            severity=severity,
        ))
    return findings


def mark_provenance_status(findings: list[ClinicalFinding], gate_failures: dict[str, list[str]]) -> None:
    """Set provenanceStatus based on evidence gate results."""
    for finding in findings:
        if gate_failures.get(finding.id):
            finding.provenanceStatus = "incomplete"
