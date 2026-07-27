"""Resolve supporting guideline context for clinical findings."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.services.evidence.evidence_provenance import resolve_evidence_provenance
from backend.services.evidence.knowledge_source_registry import resolve_knowledge_source
from backend.services.evidence.guideline_registry import infer_source_id

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots" / "snapshots" / "snap_2026_07_clinical_v1"

# Primary FDA dose findings may cite separate guideline criteria as supporting context.
RELATED_SUPPORTING_CRITERION_IDS: dict[str, list[str]] = {
    "crit_dose_override_zolpidem_geriatric_max": ["crit_deprescribing_beers_zolpidem_elderly"],
}

_CRITERION_CACHE: dict[str, dict[str, Any]] = {}
_EVIDENCE_CACHE: dict[str, dict[str, Any]] = {}


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _criterion(criterion_id: str) -> dict[str, Any] | None:
    if criterion_id in _CRITERION_CACHE:
        return _CRITERION_CACHE[criterion_id]
    loaded = _load_json(_SNAPSHOT_ROOT / "criteria" / f"{criterion_id}.json")
    if loaded:
        _CRITERION_CACHE[criterion_id] = loaded
    return loaded


def _evidence(evidence_id: str) -> dict[str, Any] | None:
    if evidence_id in _EVIDENCE_CACHE:
        return _EVIDENCE_CACHE[evidence_id]
    loaded = _load_json(_SNAPSHOT_ROOT / "evidence" / f"{evidence_id}.json")
    if loaded:
        _EVIDENCE_CACHE[evidence_id] = loaded
    return loaded


def _medication_name(entry: dict[str, Any], patient: dict | None) -> str | None:
    if entry.get("medication"):
        return str(entry["medication"])
    if entry.get("display_name"):
        return str(entry["display_name"])
    facts = entry.get("patient_facts") or entry.get("patientFacts") or []
    for fact in facts:
        if isinstance(fact, dict) and fact.get("type") == "medication":
            return fact.get("displayName")
    return None


def _population_label(patient: dict | None) -> str:
    age = (patient or {}).get("age")
    if age is not None and int(age) >= 65:
        return "Older adults"
    return "Adults"


def _guideline_from_source(source_id: str | None, *, fallback_title: str = "", fallback_org: str = "") -> dict[str, Any]:
    source = resolve_knowledge_source(source_id)
    if source:
        return source.to_dict()
    return {
        "sourceId": source_id,
        "organization": fallback_org,
        "guideline": fallback_title,
        "title": fallback_title,
    }


def build_supporting_guideline_detail(
    criterion_id: str,
    *,
    entry: dict[str, Any] | None = None,
    patient: dict | None = None,
) -> dict[str, Any] | None:
    criterion = _criterion(criterion_id)
    if not criterion:
        return None

    evidence_ids = criterion.get("evidenceIds") or []
    evidence_raw = _evidence(evidence_ids[0]) if evidence_ids else None
    evidence = resolve_evidence_provenance(evidence_raw)
    legacy = criterion.get("legacyRuleGates") or {}
    source_id = evidence.get("sourceId") or infer_source_id(
        title=str((evidence_raw or {}).get("sourceTitle") or legacy.get("source") or ""),
        organization=str((evidence_raw or {}).get("organization") or legacy.get("source") or ""),
    )
    knowledge = _guideline_from_source(
        source_id,
        fallback_title=(evidence_raw or {}).get("sourceTitle") or legacy.get("source") or "Guideline source",
        fallback_org=(evidence_raw or {}).get("organization") or legacy.get("source") or "Guideline source",
    )
    organization = knowledge.get("organization") or legacy.get("source") or "Guideline source"
    guideline_name = knowledge.get("guideline") or (evidence_raw or {}).get("sourceTitle") or organization
    medication = _medication_name(entry or {}, patient)
    concern = (
        criterion.get("sourceLanguage")
        or legacy.get("reason")
        or (evidence_raw or {}).get("excerpt")
        or ""
    )

    primary_label = "FDA label"
    if entry:
        for item in entry.get("evidence") or []:
            if isinstance(item, dict) and str(item.get("source") or "").lower().startswith("fda"):
                primary_label = item.get("source") or primary_label
                break
            source_type = str(item.get("source_type") or item.get("sourceType") or "").lower()
            if source_type in {"label", "dailymed_label"}:
                primary_label = item.get("source") or item.get("sourceTitle") or primary_label
                break

    how_it_supports = (
        f"The {primary_label} establishes the recommended geriatric dose. "
        f"The {guideline_name} provides additional geriatric safety context supporting "
        "review of continued use and dose burden."
    )

    snapshot_id = criterion.get("knowledgeSnapshotId") or "snap_2026_07_clinical_v1"
    if knowledge.get("snapshotIds"):
        snapshot_id = knowledge["snapshotIds"][0]

    return {
        "id": criterion_id,
        "sourceType": "guideline",
        "relationship": "supporting",
        "sourceId": source_id,
        "organization": organization,
        "guideline": guideline_name,
        "guidelineDisplay": guideline_name,
        "title": knowledge.get("title") or guideline_name,
        "medication": medication,
        "population": _population_label(patient),
        "guidelineConcern": concern,
        "howItSupports": how_it_supports,
        "recommendationRelationship": "Supporting evidence only",
        "recommendationNote": (
            f"This guideline did not independently generate the {primary_label} dose-exceedance finding."
        ),
        "document": knowledge.get("guideline") or guideline_name,
        "version": knowledge.get("version") or criterion.get("knowledgeSnapshotId") or "snap_2026_07_clinical_v1",
        "sectionLocator": evidence.get("sectionTitle") or (evidence_raw or {}).get("sectionTitle") or legacy.get("action") or "—",
        "knowledgeSnapshotId": snapshot_id,
        "snapshotId": snapshot_id,
        "retrievedAt": knowledge.get("retrievedAt"),
        "contentHash": knowledge.get("contentHash"),
        "originalSourceUrl": knowledge.get("originalSourceUrl"),
        "navigationUrl": knowledge.get("navigationUrl"),
        "doi": knowledge.get("doi"),
        "publisher": knowledge.get("publisher"),
        "publicationDate": knowledge.get("publicationDate"),
        "localPdf": knowledge.get("localPdf"),
        "criterionId": criterion_id,
        "excerpt": evidence.get("excerpt") or (evidence_raw or {}).get("excerpt"),
    }


def _related_supporting_ids(structured_id: str | None) -> list[str]:
    if not structured_id:
        return []
    ids: list[str] = list(RELATED_SUPPORTING_CRITERION_IDS.get(structured_id, []))
    criterion = _criterion(structured_id)
    if criterion:
        for related_id in criterion.get("relatedSupportingCriterionIds") or []:
            related = str(related_id)
            if related not in ids:
                ids.append(related)
    return ids


def resolve_supporting_guidelines(
    entry: dict[str, Any],
    *,
    patient: dict | None = None,
) -> list[dict[str, Any]]:
    """Build supporting guideline payloads for a catalog / clinical finding entry."""
    guidelines: list[dict[str, Any]] = []
    seen: set[str] = set()

    structured_id = (
        entry.get("structured_criterion_id")
        or entry.get("structuredCriterionId")
        or entry.get("finding_id")
        or entry.get("id")
    )
    if isinstance(structured_id, str) and not structured_id.startswith("crit_"):
        structured_id = entry.get("structured_criterion_id") or entry.get("structuredCriterionId")
    for related_id in _related_supporting_ids(structured_id):
        detail = build_supporting_guideline_detail(related_id, entry=entry, patient=patient)
        if detail and detail["id"] not in seen:
            seen.add(detail["id"])
            guidelines.append(detail)

    for related_id in entry.get("relatedSupportingCriterionIds") or []:
        detail = build_supporting_guideline_detail(str(related_id), entry=entry, patient=patient)
        if detail and detail["id"] not in seen:
            seen.add(detail["id"])
            guidelines.append(detail)

    for ref in entry.get("supporting_references") or []:
        if not isinstance(ref, dict):
            continue
        source = str(ref.get("source") or "").lower()
        role = str(ref.get("role") or "").lower()
        if "guideline" not in source and role not in {"supporting", "guideline"}:
            continue
        guideline_id = ref.get("criterion_id") or ref.get("structured_criterion_id") or ref.get("id")
        if guideline_id:
            detail = build_supporting_guideline_detail(str(guideline_id), entry=entry, patient=patient)
            if detail and detail["id"] not in seen:
                seen.add(detail["id"])
                guidelines.append(detail)
            continue
        label = ref.get("source") or ref.get("title") or "Supporting guideline"
        synthetic_id = f"supporting_ref:{label}"
        if synthetic_id in seen:
            continue
        seen.add(synthetic_id)
        provenance = resolve_evidence_provenance(ref)
        source_id = provenance.get("sourceId") or infer_source_id(title=label)
        knowledge = _guideline_from_source(source_id, fallback_title=label)
        guidelines.append({
            "id": synthetic_id,
            "sourceType": "guideline",
            "relationship": "supporting",
            "sourceId": source_id,
            "organization": knowledge.get("organization") or label,
            "guideline": label,
            "guidelineDisplay": label,
            "title": knowledge.get("title") or label,
            "medication": _medication_name(entry, patient),
            "population": _population_label(patient),
            "guidelineConcern": provenance.get("excerpt") or ref.get("section") or "",
            "howItSupports": provenance.get("excerpt") or "Provides supporting geriatric safety context.",
            "recommendationRelationship": "Supporting evidence only",
            "recommendationNote": "This reference supports clinical context but did not independently generate the primary finding.",
            "document": knowledge.get("guideline") or label,
            "version": knowledge.get("version") or entry.get("knowledge_snapshot_id") or entry.get("knowledgeSnapshotId"),
            "sectionLocator": ref.get("section") or "—",
            "knowledgeSnapshotId": entry.get("knowledge_snapshot_id") or entry.get("knowledgeSnapshotId"),
            "snapshotId": entry.get("knowledge_snapshot_id") or entry.get("knowledgeSnapshotId"),
            "originalSourceUrl": knowledge.get("originalSourceUrl"),
            "navigationUrl": knowledge.get("navigationUrl"),
            "doi": knowledge.get("doi"),
            "publisher": knowledge.get("publisher"),
            "publicationDate": knowledge.get("publicationDate"),
            "localPdf": knowledge.get("localPdf"),
        })

    return guidelines


def supporting_guideline_from_catalog_evidence(
    item: dict[str, Any],
    *,
    entry: dict[str, Any] | None = None,
    patient: dict | None = None,
    index: int = 0,
) -> dict[str, Any]:
    provenance = resolve_evidence_provenance(item)
    label = (provenance.get("sourceTitle") or item.get("source") or item.get("organization") or "Guideline").strip()
    excerpt = (
        provenance.get("excerpt")
        or item.get("evidence_excerpt")
        or item.get("citation")
        or item.get("summary")
        or ""
    )
    source_id = provenance.get("sourceId") or infer_source_id(title=label, organization=provenance.get("organization") or "")
    knowledge = _guideline_from_source(source_id, fallback_title=label, fallback_org=provenance.get("organization") or "")
    return {
        "id": provenance.get("id") or item.get("id") or f"guideline_evidence:{index}:{label}",
        "sourceType": "guideline",
        "relationship": "supporting",
        "sourceId": source_id,
        "organization": knowledge.get("organization") or label,
        "guideline": label,
        "guidelineDisplay": label,
        "title": knowledge.get("title") or label,
        "medication": _medication_name(entry or {}, patient),
        "population": _population_label(patient),
        "guidelineConcern": excerpt,
        "howItSupports": excerpt or "Provides supporting clinical context for this finding.",
        "recommendationRelationship": "Supporting evidence only",
        "recommendationNote": (
            "This guideline supports clinical context but did not independently generate the primary finding."
        ),
        "document": knowledge.get("guideline") or label,
        "version": knowledge.get("version") or (entry or {}).get("knowledge_snapshot_id") or (entry or {}).get("knowledgeSnapshotId"),
        "sectionLocator": provenance.get("sectionTitle") or item.get("section") or item.get("sectionTitle") or "—",
        "knowledgeSnapshotId": (entry or {}).get("knowledge_snapshot_id") or (entry or {}).get("knowledgeSnapshotId"),
        "snapshotId": (entry or {}).get("knowledge_snapshot_id") or (entry or {}).get("knowledgeSnapshotId"),
        "originalSourceUrl": knowledge.get("originalSourceUrl"),
        "navigationUrl": knowledge.get("navigationUrl"),
        "doi": knowledge.get("doi"),
        "publisher": knowledge.get("publisher"),
        "publicationDate": knowledge.get("publicationDate"),
        "localPdf": knowledge.get("localPdf"),
        "excerpt": excerpt,
    }


def geriatric_dose_reason_from_entry(entry: dict[str, Any]) -> str | None:
    """Prefer FDA-recommended geriatric dose wording over ambiguous 'maximum' language."""
    dose_check = entry.get("dose_check") or entry.get("doseCheck") or {}
    if isinstance(dose_check, dict) and dose_check.get("status") == "exceeds_limit":
        max_mg = dose_check.get("max_parsed_mg")
        if max_mg is not None:
            return f"Documented regimen exceeds the FDA-recommended geriatric dose of {max_mg:g} mg/day."
        note = dose_check.get("note")
        if note:
            return str(note).replace("geriatric max", "FDA-recommended geriatric dose")
    clinical_reason = str(entry.get("clinical_reason") or entry.get("rationale") or "")
    if "geriatric max" in clinical_reason.lower():
        return clinical_reason.replace("geriatric max", "FDA-recommended geriatric dose")
    return None


def geriatric_dose_clinician_prompt(max_mg: float | int | None) -> str | None:
    if max_mg is None:
        return None
    return (
        f"The FDA label recommends {max_mg:g} mg in elderly or debilitated patients. "
        "Review whether the current dose should be reduced based on the patient's clinical status, "
        "treatment response, and fall or cognitive risk."
    )
