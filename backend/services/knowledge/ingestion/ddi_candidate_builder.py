"""Build StructuredCriterion and evidence records from extracted DDI candidates."""

from __future__ import annotations

import re
from typing import Any

from backend.services.evidence.dailymed import dailymed_drug_info_url
from backend.services.knowledge.ingestion.ddi_extractor import ExtractedDdiCandidate
from backend.services.knowledge.ingestion.spl_document import GovernedSplDocument
from backend.services.knowledge.ingestion.versions import (
    DDI_EXTRACTOR_VERSION,
    INGESTION_PIPELINE_VERSION,
    SPL_SECTION_PARSER_VERSION,
)
from backend.services.knowledge.provenance_policy import stamp_source_extracted_criterion


def _clinical_codes(codes: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {
            "system": item["system"],
            "code": str(item["code"]),
            "display": item.get("display") or str(item["code"]),
        }
        for item in codes
    ]


def _criterion_id(
    *,
    snapshot_id: str,
    setid: str,
    candidate: ExtractedDdiCandidate,
    subject_codes: list[dict[str, str]],
    object_codes: list[dict[str, str]],
) -> str:
    subject_token = subject_codes[0]["code"] if subject_codes else "unknown"
    object_token = object_codes[0]["code"] if object_codes else "unknown"
    section_token = re.sub(r"[^a-z0-9]+", "_", candidate.section_key.lower()).strip("_")
    return (
        f"crit_src_{section_token}_ddi_{subject_token}_{object_token}_{setid[:8]}"
    )


def build_ddi_source_provenance(
    *,
    document: GovernedSplDocument,
    candidate: ExtractedDdiCandidate,
    knowledge_snapshot_id: str,
    companion_document: GovernedSplDocument | None = None,
    validation_record_id: str | None = None,
) -> dict[str, Any]:
    source_version = document.effective_time or document.published_date or "unknown"
    provenance: dict[str, Any] = {
        "sourceDocumentId": f"dailymed:setid:{document.setid}",
        "sourceVersion": source_version,
        "sourceSection": candidate.section_key,
        "sourceSpan": candidate.source_span_normalized,
        "sourceSpanOriginal": candidate.source_span_original,
        "sourceSpanNormalized": candidate.source_span_normalized,
        "extractionMethod": f"{INGESTION_PIPELINE_VERSION}/{candidate.extractor_version}",
        "validationRecordId": validation_record_id or "pending",
        "knowledgeSnapshotId": knowledge_snapshot_id,
        "labelSetId": document.setid,
        "publishedDate": document.published_date,
        "effectiveTime": document.effective_time,
        "retrievedAt": document.retrieved_at,
        "documentHash": document.document_hash,
        "parserVersion": SPL_SECTION_PARSER_VERSION,
        "extractorVersion": candidate.extractor_version or DDI_EXTRACTOR_VERSION,
        "sourceTitle": document.title,
        "labelRole": candidate.label_role,
        "matchedInteractantToken": candidate.matched_interactant_token,
    }
    if companion_document is not None:
        provenance["companionLabelSetId"] = companion_document.setid
        provenance["companionDocumentHash"] = companion_document.document_hash
        provenance["companionRetrievedAt"] = companion_document.retrieved_at
        provenance["companionSourceTitle"] = companion_document.title
    return provenance


def ddi_candidate_to_structured_criterion(
    *,
    document: GovernedSplDocument,
    candidate: ExtractedDdiCandidate,
    subject_codes: list[dict[str, str]],
    object_codes: list[dict[str, str]],
    knowledge_snapshot_id: str,
    companion_document: GovernedSplDocument | None = None,
    validation_record_id: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    criterion_id = _criterion_id(
        snapshot_id=knowledge_snapshot_id,
        setid=document.setid,
        candidate=candidate,
        subject_codes=subject_codes,
        object_codes=object_codes,
    )
    evidence_id = f"ev_{criterion_id.removeprefix('crit_')}"
    source_provenance = build_ddi_source_provenance(
        document=document,
        candidate=candidate,
        knowledge_snapshot_id=knowledge_snapshot_id,
        companion_document=companion_document,
        validation_record_id=validation_record_id,
    )

    criterion: dict[str, Any] = {
        "id": criterion_id,
        "knowledgeSnapshotId": knowledge_snapshot_id,
        "subjectCodes": _clinical_codes(subject_codes),
        "objectCodes": _clinical_codes(object_codes),
        "criterionType": "drug_interaction",
        "matchedCondition": f"ddi_{candidate.matched_interactant_token}",
        "applicability": candidate.applicability(),
        "sourceAction": candidate.source_action,
        "sourceLanguage": candidate.source_span_original,
        "sourceStrength": candidate.source_strength,
        "clinicalAction": "review",
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "extracted",
        "validationMethod": "pending_source_validation",
        "extractionModelVersion": candidate.extractor_version,
    }
    criterion = stamp_source_extracted_criterion(
        criterion,
        source_provenance=source_provenance,
    )
    criterion["lifecycleStatus"] = "extracted"
    criterion["validationMethod"] = "pending_source_validation"

    evidence_records: list[dict[str, Any]] = [{
        "id": evidence_id,
        "sourceType": "dailymed_label",
        "sourceTitle": document.title,
        "excerpt": candidate.source_span_original,
        "organization": "FDA",
        "sectionTitle": candidate.section_key.replace("_", " ").title(),
        "canonicalUrl": dailymed_drug_info_url(document.setid),
        "documentVersion": source_provenance["sourceVersion"],
        "retrievedAt": document.retrieved_at,
        "labelSetId": document.setid,
        "documentHash": document.document_hash,
    }]
    return criterion, evidence_records


def build_supplemental_evidence(
    *,
    document: GovernedSplDocument,
    candidate: ExtractedDdiCandidate,
    criterion_id: str,
    suffix: str,
) -> dict[str, Any]:
    evidence_id = f"ev_{criterion_id.removeprefix('crit_')}_{suffix}"
    return {
        "id": evidence_id,
        "sourceType": "dailymed_label",
        "sourceTitle": document.title,
        "excerpt": candidate.source_span_original,
        "organization": "FDA",
        "sectionTitle": candidate.section_key.replace("_", " ").title(),
        "canonicalUrl": dailymed_drug_info_url(document.setid),
        "documentVersion": document.effective_time or document.published_date or "unknown",
        "retrievedAt": document.retrieved_at,
        "labelSetId": document.setid,
        "documentHash": document.document_hash,
    }
