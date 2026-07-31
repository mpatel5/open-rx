"""Build StructuredCriterion and evidence records from extracted CI candidates."""

from __future__ import annotations

import re
from typing import Any

from backend.services.evidence.dailymed import dailymed_drug_info_url
from backend.services.knowledge.ingestion.ci_extractor import ExtractedCiCandidate
from backend.services.knowledge.ingestion.spl_document import GovernedSplDocument
from backend.services.knowledge.ingestion.versions import (
    CI_EXTRACTOR_VERSION,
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
    setid: str,
    candidate: ExtractedCiCandidate,
    subject_codes: list[dict[str, str]],
) -> str:
    subject_token = subject_codes[0]["code"] if subject_codes else "unknown"
    section_token = re.sub(r"[^a-z0-9]+", "_", candidate.section_key.lower()).strip("_")
    condition_token = re.sub(r"[^a-z0-9]+", "_", candidate.condition_id.lower()).strip("_")
    return f"crit_src_{section_token}_{condition_token}_{subject_token}_{setid[:8]}"


def build_ci_source_provenance(
    *,
    document: GovernedSplDocument,
    candidate: ExtractedCiCandidate,
    knowledge_snapshot_id: str,
    validation_record_id: str | None = None,
) -> dict[str, Any]:
    source_version = document.effective_time or document.published_date or "unknown"
    return {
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
        "extractorVersion": candidate.extractor_version or CI_EXTRACTOR_VERSION,
        "sourceTitle": document.title,
        "matchedConditionToken": candidate.matched_condition_token,
        "terminologySystem": candidate.terminology_system,
        "terminologyVersion": candidate.terminology_version,
        "patientFactBindingVersion": candidate.patient_fact_binding_version,
        "terminologyMappings": [
            {
                "sourceToken": candidate.matched_condition_token,
                "conceptId": candidate.condition_id,
                "terminologySystem": candidate.terminology_system,
                "terminologyVersion": candidate.terminology_version,
                "patientFactBindingVersion": candidate.patient_fact_binding_version,
            }
        ],
    }


def ci_candidate_to_structured_criterion(
    *,
    document: GovernedSplDocument,
    candidate: ExtractedCiCandidate,
    subject_codes: list[dict[str, str]],
    knowledge_snapshot_id: str,
    validation_record_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    criterion_id = _criterion_id(
        setid=document.setid,
        candidate=candidate,
        subject_codes=subject_codes,
    )
    evidence_id = f"ev_{criterion_id.removeprefix('crit_')}"
    source_provenance = build_ci_source_provenance(
        document=document,
        candidate=candidate,
        knowledge_snapshot_id=knowledge_snapshot_id,
        validation_record_id=validation_record_id,
    )

    criterion: dict[str, Any] = {
        "id": criterion_id,
        "knowledgeSnapshotId": knowledge_snapshot_id,
        "subjectCodes": _clinical_codes(subject_codes),
        "criterionType": candidate.criterion_type,
        "matchedCondition": candidate.condition_id,
        "applicability": candidate.applicability,
        "sourceAction": candidate.source_action,
        "sourceLanguage": candidate.source_span_original,
        "sourceStrength": candidate.source_strength,
        "clinicalAction": "avoid",
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "extracted",
        "validationMethod": "pending_source_validation",
        "extractionModelVersion": candidate.extractor_version,
    }
    if candidate.trigger_id:
        criterion["triggerId"] = candidate.trigger_id
    criterion = stamp_source_extracted_criterion(
        criterion,
        source_provenance=source_provenance,
    )
    criterion["lifecycleStatus"] = "extracted"
    criterion["validationMethod"] = "pending_source_validation"

    evidence = {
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
    }
    return criterion, evidence
