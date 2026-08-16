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
from backend.services.findings.supporting_guidelines import (
    geriatric_dose_clinician_prompt,
    geriatric_dose_reason_from_entry,
    resolve_supporting_guidelines,
    supporting_guideline_from_catalog_evidence,
)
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
    explicit = str(item.get("source_type") or item.get("sourceType") or "").lower()
    if explicit in {"guideline_rag", "guideline", "clinical_guideline"}:
        return "guideline_rag"
    if explicit in {"fda_label", "dailymed_label", "label"}:
        return "dailymed_label"
    if explicit == "medlineplus":
        return "medlineplus"

    classified = classify_evidence_item(item)
    kind = classified.get("kind") or ""
    source = (item.get("source") or item.get("sourceTitle") or "").lower()
    url = (item.get("reference_url") or item.get("url") or "").lower()

    if "medline" in source:
        return "medlineplus"
    if (
        kind == "society_guideline"
        or "guideline" in source
        or "beers" in source
        or "stopp" in source
        or "agsjournals" in url
        or "geriatricscareonline" in url
    ):
        return "guideline_rag"
    if kind == "fda_dailymed" or "dailymed" in url or "openfda" in url or "fda" in source:
        return "dailymed_label"
    if "guideline" in url or "heart.org" in url or "diabetes.org" in url:
        return "guideline_rag"
    return "dailymed_label"


def _primary_source_type(item: dict) -> str:
    source_type = _infer_source_type(item)
    if source_type == "dailymed_label":
        return "fda_label"
    if source_type == "guideline_rag":
        return "guideline"
    return source_type


def _evidence_display_title(item: dict) -> str:
    title = (item.get("source") or item.get("sourceTitle") or item.get("organization") or "").strip()
    if title and title.lower() not in {"fda_label", "dailymed_label", "guideline_rag", "guideline"}:
        return title
    source_type = str(item.get("source_type") or item.get("sourceType") or _infer_source_type(item)).lower()
    if source_type in {"fda_label", "dailymed_label", "label"}:
        return "FDA label"
    if source_type in {"guideline", "guideline_rag"}:
        return "Guideline"
    if source_type == "medlineplus":
        return "MedlinePlus"
    return title or "Clinical source"


def _catalog_evidence_items(entry: dict) -> list[dict]:
    items = [item for item in (entry.get("evidence") or []) if isinstance(item, dict)]
    if items:
        return items
    if entry.get("reference_url"):
        return [{
            "source": entry.get("source") or "FDA DailyMed",
            "reference_url": entry.get("reference_url"),
            "citation": entry.get("recommendation") or entry.get("clinical_reason"),
        }]
    return []


def _partition_catalog_evidence(entry: dict) -> tuple[list[dict], list[dict]]:
    primary_raw: list[dict] = []
    guideline_raw: list[dict] = []
    for item in _catalog_evidence_items(entry):
        if _infer_source_type(item) == "guideline_rag":
            guideline_raw.append(item)
        else:
            primary_raw.append(item)
    # Guideline-only findings (e.g. Beers deprescribing) use the guideline as
    # primary evidence — otherwise the finding ships with an empty evidence list
    # and the UI only exposes the navigation portal link.
    if not primary_raw and guideline_raw:
        return guideline_raw, []
    return primary_raw, guideline_raw


def _medication_name_from_entry(entry: dict | None) -> str | None:
    if not entry:
        return None
    if entry.get("medication"):
        return str(entry["medication"])
    if entry.get("display_name"):
        return str(entry["display_name"])
    matched = entry.get("matched_medications") or []
    if matched:
        return str(matched[0])
    return None


def _resolve_source_id(item: dict, entry: dict | None = None) -> str | None:
    from backend.services.evidence.evidence_provenance import normalize_evidence_record
    from backend.services.evidence.knowledge_source_registry import normalize_evidence_source_id

    provenance = normalize_evidence_record(item)
    title = str(item.get("source") or item.get("sourceTitle") or "")
    organization = str(item.get("organization") or "")
    return normalize_evidence_source_id(
        provenance.get("sourceId"),
        title=title,
        organization=organization,
    )


def _build_clinical_evidence(
    item: dict,
    *,
    finding_id: str,
    index: int,
    entry: dict | None = None,
) -> ClinicalEvidence:
    from backend.services.evidence.evidence_provenance import normalize_evidence_record

    excerpt = (
        item.get("evidence_excerpt")
        or item.get("citation")
        or item.get("excerpt_display")
        or item.get("summary")
        or item.get("excerpt")
        or ""
    )
    provenance = normalize_evidence_record(item)
    source_type = _infer_source_type(item)
    source_title = (item.get("source") or item.get("document_title") or item.get("sourceTitle") or "Clinical source").strip()
    return ClinicalEvidence(
        id=f"ev_{finding_id}_{index}",
        sourceType=source_type,
        sourceTitle=source_title,
        excerpt=str(excerpt).strip(),
        organization=provenance.get("organization") or item.get("organization"),
        sectionTitle=provenance.get("sectionTitle") or item.get("section") or item.get("sectionTitle"),
        sourceId=provenance.get("sourceId") or _resolve_source_id(item, entry),
        knowledgeSnapshotId=provenance.get("snapshotId") or provenance.get("knowledgeSnapshotId"),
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


def _duplicate_finding_key(entry: dict) -> tuple[str, str] | None:
    title = str(
        entry.get("pair_label")
        or entry.get("headline")
        or entry.get("display_name")
        or entry.get("medication")
        or ""
    ).strip().lower()
    reason = str(
        entry.get("clinical_reason")
        or entry.get("rationale")
        or entry.get("source_language")
        or ""
    ).strip().lower()[:160]
    if not title or not reason:
        return None
    return (title, reason)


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
    primary_raw, guideline_raw = _partition_catalog_evidence(entry)
    evidence_items = [
        _build_clinical_evidence(item, finding_id=finding_id, index=index, entry=entry)
        for index, item in enumerate(primary_raw)
    ]

    supporting_guidelines = resolve_supporting_guidelines(entry, patient=patient)
    seen_guideline_ids = {item["id"] for item in supporting_guidelines}
    for index, item in enumerate(guideline_raw):
        derived = supporting_guideline_from_catalog_evidence(
            item,
            entry=entry,
            patient=patient,
            index=index,
        )
        if derived["id"] not in seen_guideline_ids:
            seen_guideline_ids.add(derived["id"])
            supporting_guidelines.append(derived)
    primary_evidence = []
    for index, item in enumerate(primary_raw):
        payload = {
            "source_type": _primary_source_type(item),
            "relationship": "primary",
            "sourceTitle": _evidence_display_title(item),
            "sourceId": _resolve_source_id(item, entry),
            "sectionTitle": item.get("section") or item.get("sectionTitle"),
            "reference_url": (
                item.get("reference_url")
                or item.get("canonicalUrl")
                or item.get("canonical_url")
                or item.get("url")
            ),
            "excerpt": (
                item.get("evidence_excerpt")
                or item.get("citation")
                or item.get("excerpt")
                or item.get("summary")
            ),
        }
        if index < len(evidence_items):
            payload["sourceTitle"] = _evidence_display_title(item) or evidence_items[index].sourceTitle
            payload["sourceId"] = payload["sourceId"] or evidence_items[index].sourceId
            payload["sectionTitle"] = payload["sectionTitle"] or evidence_items[index].sectionTitle
        primary_evidence.append({key: value for key, value in payload.items() if value is not None})

    source_action = _source_action_from_entry(entry)
    patient_application = _patient_application_from_entry(entry, patient_facts)
    geriatric_reason = geriatric_dose_reason_from_entry(entry)
    reason = geriatric_reason or str(entry.get("clinical_reason") or entry.get("rationale") or "")
    dose_check = entry.get("dose_check") or entry.get("doseCheck") or {}
    geriatric_prompt = None
    if isinstance(dose_check, dict):
        geriatric_prompt = geriatric_dose_clinician_prompt(dose_check.get("max_parsed_mg"))
    clinician_prompt = geriatric_prompt or build_clinician_prompt(source_action, patient_application)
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
        reason=reason or str(entry.get("clinical_reason") or entry.get("rationale") or summary),
        recommendation=recommendation,
        patientFacts=patient_facts,
        evidence=evidence_items,
        provenanceStatus="verified",
        sourceAgreement=agreement,  # type: ignore[arg-type]
        conflictNote=conflict_note,
        structuredCriterionId=(
            entry.get("structured_criterion_id")
            or entry.get("structuredCriterionId")
            or entry.get("finding_id")
        ),
        primaryEvidence=primary_evidence or None,
        supportingGuidelines=supporting_guidelines or None,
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
    seen_pair_reasons: set[tuple[str, str]] = set()
    for index, entry in enumerate(entries, start=1):
        severity = _normalize_severity(entry)
        if severity is None:
            continue
        pair_key = _duplicate_finding_key(entry)
        if pair_key and pair_key in seen_pair_reasons:
            continue
        if pair_key:
            seen_pair_reasons.add(pair_key)
        findings.append(_catalog_entry_to_clinical_finding(
            entry,
            analysis_id=analysis_id,
            rank=len(findings) + 1,
            patient=patient,
            severity=severity,
        ))
    return findings


def mark_provenance_status(findings: list[ClinicalFinding], gate_failures: dict[str, list[str]]) -> None:
    """Set provenanceStatus based on evidence gate results."""
    for finding in findings:
        if gate_failures.get(finding.id):
            finding.provenanceStatus = "incomplete"
