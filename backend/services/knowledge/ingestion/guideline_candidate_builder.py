"""Build StructuredCriterion and evidence records from extracted guideline candidates."""

from __future__ import annotations

import re
from typing import Any

from backend.services.knowledge.ingestion.guideline_document import GovernedGuidelineDocument
from backend.services.knowledge.ingestion.guideline_extractor import ExtractedGuidelineCandidate
from backend.services.knowledge.ingestion.versions import (
    GUIDELINE_EXTRACTOR_VERSION,
    GUIDELINE_INGESTION_PIPELINE_VERSION,
    GUIDELINE_SECTION_PARSER_VERSION,
)
from backend.services.knowledge.provenance_policy import stamp_source_extracted_criterion


def _criterion_id(*, document: GovernedGuidelineDocument, candidate: ExtractedGuidelineCandidate) -> str:
    section_token = re.sub(r"[^a-z0-9]+", "_", candidate.section_key.lower()).strip("_")
    doc_token = document.document_id.replace("-", "_")
    return f"crit_src_{section_token}_{doc_token}_{document.document_hash[:8]}"


def build_guideline_source_provenance(
    *,
    document: GovernedGuidelineDocument,
    candidate: ExtractedGuidelineCandidate,
    knowledge_snapshot_id: str,
    validation_record_id: str | None = None,
) -> dict[str, Any]:
    return {
        "sourceDocumentId": f"guideline:{document.document_id}",
        "sourceVersion": document.version,
        "sourceSection": candidate.section_key,
        "sourceSpan": candidate.source_span_normalized,
        "sourceSpanOriginal": candidate.source_span_original,
        "sourceSpanNormalized": candidate.source_span_normalized,
        "extractionMethod": f"{GUIDELINE_INGESTION_PIPELINE_VERSION}/{candidate.extractor_version}",
        "validationRecordId": validation_record_id or "pending",
        "knowledgeSnapshotId": knowledge_snapshot_id,
        "labelSetId": document.document_id,
        "documentHash": document.document_hash,
        "retrievedAt": document.retrieved_at,
        "parserVersion": GUIDELINE_SECTION_PARSER_VERSION,
        "extractorVersion": candidate.extractor_version or GUIDELINE_EXTRACTOR_VERSION,
        "sourceTitle": document.title,
        "sourceOrganization": document.organization,
        "publicationDate": document.published_date,
        "sectionHierarchy": candidate.section_hierarchy,
        "recommendationClass": candidate.recommendation_class,
        "evidenceLevel": candidate.evidence_level,
        "terminologyMappings": candidate.terminology_mappings,
        "patientFactBindingVersion": candidate.patient_fact_binding_version,
    }


def guideline_candidate_to_structured_criterion(
    *,
    document: GovernedGuidelineDocument,
    candidate: ExtractedGuidelineCandidate,
    knowledge_snapshot_id: str,
    validation_record_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    criterion_id = _criterion_id(document=document, candidate=candidate)
    evidence_id = f"ev_{criterion_id.removeprefix('crit_')}"
    source_provenance = build_guideline_source_provenance(
        document=document,
        candidate=candidate,
        knowledge_snapshot_id=knowledge_snapshot_id,
        validation_record_id=validation_record_id,
    )

    criterion: dict[str, Any] = {
        "id": criterion_id,
        "knowledgeSnapshotId": knowledge_snapshot_id,
        "subjectCodes": [],
        "criterionType": candidate.criterion_type,
        "routeId": candidate.route_id,
        "matchedCondition": document.topic_id or candidate.section_key,
        "applicability": candidate.eligible_patient_expression,
        "sourceAction": candidate.source_action,
        "sourceLanguage": candidate.source_span_original,
        "sourceStrength": candidate.source_strength,
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "extracted",
        "validationMethod": "pending_source_validation",
        "extractionModelVersion": candidate.extractor_version,
        "sourceDerivedRecommendation": {
            "eligiblePatientExpression": candidate.eligible_patient_expression,
            "recommendationAction": candidate.source_action,
            "qualifyingMedicationClasses": [
                {
                    "sourcePhrase": concept["sourcePhrase"],
                    "conceptId": concept["conceptId"],
                    "governedIdentifiers": {
                        "rxclassNames": concept.get("rxclassNames") or [],
                        "rxnormIngredients": concept.get("rxnormIngredients") or [],
                        "rxnormCodes": concept.get("rxnormCodes") or [],
                    },
                }
                for concept in candidate.qualifying_medication_concepts
            ],
        },
        "evaluatorDerivation": {
            "derivationKind": "recommended_therapy_absent",
            "description": (
                "Qualifying patient without governed match for a source-named qualifying anticoagulant."
            ),
            "gapCondition": {
                "absentQualifyingMedicationConcepts": candidate.qualifying_medication_concepts,
            },
        },
        "evaluatorPolicy": {
            "prioritizationPolicy": "clinical_policy_v1",
            "clinicianRecommendation": (
                "Review whether oral anticoagulation is indicated and absent from the medication list."
            ),
        },
    }
    if candidate.condition_keywords:
        criterion["requiresConditionKeywords"] = candidate.condition_keywords

    criterion = stamp_source_extracted_criterion(
        criterion,
        source_provenance=source_provenance,
    )
    criterion["lifecycleStatus"] = "extracted"
    criterion["validationMethod"] = "pending_source_validation"

    evidence = {
        "id": evidence_id,
        "sourceType": "clinical_guideline",
        "sourceTitle": document.title,
        "excerpt": candidate.source_span_original,
        "organization": document.organization,
        "sectionTitle": " / ".join(candidate.section_hierarchy) or candidate.section_key,
        "canonicalUrl": document.source_url or "",
        "documentVersion": document.version,
        "retrievedAt": document.retrieved_at,
        "documentHash": document.document_hash,
        "recommendationClass": candidate.recommendation_class,
        "evidenceLevel": candidate.evidence_level,
    }
    return criterion, evidence
