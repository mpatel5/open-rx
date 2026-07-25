"""Build StructuredCriterion and evidence records from extracted guideline candidates."""

from __future__ import annotations

import re
from typing import Any

from backend.services.knowledge.ingestion.guideline_document import GovernedGuidelineDocument
from backend.services.knowledge.ingestion.guideline_extractor import ExtractedGuidelineCandidate
from backend.services.knowledge.ingestion.guideline_pair_extractor import ExtractedGuidelinePairCandidate
from backend.services.knowledge.ingestion.clinical_action_semantics import severity_cap_for_semantics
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
        "sourceActionClassification": candidate.source_action_classification,
        "terminologyMappings": candidate.terminology_mappings,
        "patientFactBindingVersion": candidate.patient_fact_binding_version,
    }


def _source_derived_recommendation(candidate: ExtractedGuidelineCandidate) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "eligiblePatientExpression": candidate.eligible_patient_expression,
        "recommendationAction": candidate.source_action,
        "sourceActionClassification": candidate.source_action_classification,
        "permissiveLanguage": candidate.permissive_language,
        "mandatoryLanguage": candidate.mandatory_language,
        "automaticGapEvaluationEligible": candidate.automatic_gap_evaluation_eligible,
    }
    if candidate.qualifying_medication_concepts:
        payload["qualifyingMedicationClasses"] = [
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
        ]
    return payload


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
        "sourceDerivedRecommendation": _source_derived_recommendation(candidate),
        "automaticGapEvaluationEligible": candidate.automatic_gap_evaluation_eligible,
        "reviewRequired": candidate.review_required,
    }

    if candidate.automatic_gap_evaluation_eligible:
        criterion["evaluatorDerivation"] = {
            "derivationKind": "recommended_therapy_absent",
            "description": (
                "Qualifying patient without governed match for a source-named qualifying therapy."
            ),
            "gapCondition": {
                "absentQualifyingMedicationConcepts": candidate.qualifying_medication_concepts,
            },
        }
        criterion["evaluatorPolicy"] = {
            "prioritizationPolicy": "clinical_policy_v1",
            "clinicianRecommendation": (
                "Review whether the source-recommended therapy is indicated and absent from the medication list."
            ),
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
        "sourceActionClassification": candidate.source_action_classification,
    }
    return criterion, evidence


def _concept_payload(concepts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "sourcePhrase": concept["sourcePhrase"],
            "conceptId": concept["conceptId"],
            "governedIdentifiers": {
                "rxclassNames": concept.get("rxclassNames") or [],
                "rxnormIngredients": concept.get("rxnormIngredients") or [],
                "rxnormCodes": concept.get("rxnormCodes") or [],
            },
        }
        for concept in concepts
    ]


def guideline_pair_candidate_to_structured_criterion(
    *,
    document: GovernedGuidelineDocument,
    candidate: ExtractedGuidelinePairCandidate,
    knowledge_snapshot_id: str,
    validation_record_id: str | None = None,
    related_dailymed_criterion_ids: list[str] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    criterion_id = _criterion_id(document=document, candidate=candidate)
    evidence_id = f"ev_{criterion_id.removeprefix('crit_')}"
    source_provenance = build_guideline_source_provenance(
        document=document,
        candidate=candidate,
        knowledge_snapshot_id=knowledge_snapshot_id,
        validation_record_id=validation_record_id,
    )
    source_provenance["sourceContextSpans"] = candidate.source_context_spans
    source_provenance["clinicalActionSemantics"] = candidate.clinical_action_semantics

    criterion: dict[str, Any] = {
        "id": criterion_id,
        "knowledgeSnapshotId": knowledge_snapshot_id,
        "subjectCodes": [],
        "criterionType": candidate.criterion_type,
        "routeId": candidate.route_id,
        "matchedCondition": candidate.section_key,
        "applicability": candidate.eligible_patient_expression,
        "sourceAction": candidate.source_action,
        "sourceLanguage": candidate.source_span_original,
        "sourceStrength": candidate.source_strength,
        "evidenceIds": [evidence_id],
        "lifecycleStatus": "extracted",
        "validationMethod": "pending_source_validation",
        "extractionModelVersion": candidate.extractor_version,
        "sourceDerivedRecommendation": {
            **_source_derived_recommendation(candidate),
            "sourceContextSpans": candidate.source_context_spans,
            "clinicalActionSemantics": candidate.clinical_action_semantics,
            "primaryClinicalActionSemantics": candidate.primary_clinical_action_semantics,
            "automaticPairEvaluationEligible": candidate.automatic_pair_evaluation_eligible,
            "subjectMedicationConcepts": _concept_payload(candidate.subject_medication_concepts),
            "objectMedicationConcepts": _concept_payload(candidate.object_medication_concepts),
        },
        "medicationPairApplicability": {
            "subjectMedicationConcepts": candidate.subject_medication_concepts,
            "objectMedicationConcepts": candidate.object_medication_concepts,
        },
        "automaticGapEvaluationEligible": False,
        "automaticPairEvaluationEligible": candidate.automatic_pair_evaluation_eligible,
        "reviewRequired": candidate.review_required,
        "evaluatorDerivation": {
            "derivationKind": "concurrent_exposure_requires_review",
            "description": (
                "Concurrent governed matches for both source-named medication classes "
                "require bleeding-risk evaluation and individualized review."
            ),
            "pairCondition": {
                "subjectMedicationConcepts": candidate.subject_medication_concepts,
                "objectMedicationConcepts": candidate.object_medication_concepts,
            },
            "clinicalActionSemantics": {
                "sourcePrimary": (
                    candidate.primary_clinical_action_semantics[0]
                    if candidate.primary_clinical_action_semantics
                    else (
                        candidate.clinical_action_semantics[0]
                        if candidate.clinical_action_semantics
                        else "requires_evaluation"
                    )
                ),
                "supportiveContext": candidate.clinical_action_semantics,
                "evaluatorDerivation": "minimize_bleeding_risk",
                "doesNotImply": ["contraindicated", "mandatory_discontinuation"],
            },
        },
        "evaluatorPolicy": {
            "prioritizationPolicy": "clinical_policy_v1",
            "severityCap": severity_cap_for_semantics(candidate.clinical_action_semantics),
            "clinicianRecommendation": (
                "Review concurrent anticoagulant and NSAID exposure for modifiable bleeding "
                "risk factors; individualized review is required before changing therapy."
            ),
        },
        "relatedDailyMedCriterionIds": related_dailymed_criterion_ids or [],
        "relatedDailyMedSnapshotId": "snap_2026_08_dailymed_combined_v1",
    }
    if candidate.condition_keywords:
        criterion["requiresConditionKeywords"] = candidate.condition_keywords

    criterion = stamp_source_extracted_criterion(
        criterion,
        source_provenance=source_provenance,
    )
    criterion["lifecycleStatus"] = "extracted"
    criterion["validationMethod"] = "pending_source_validation"

    evidence_records = [
        {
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
            "sourceActionClassification": candidate.source_action_classification,
            "evidenceRole": "primary_recommendation",
        }
    ]
    for index, span in enumerate(candidate.source_context_spans, start=1):
        evidence_records.append(
            {
                "id": f"{evidence_id}_context_{index}",
                "sourceType": "clinical_guideline",
                "sourceTitle": document.title,
                "excerpt": span,
                "organization": document.organization,
                "sectionTitle": " / ".join(candidate.section_hierarchy) or candidate.section_key,
                "canonicalUrl": document.source_url or "",
                "documentVersion": document.version,
                "retrievedAt": document.retrieved_at,
                "documentHash": document.document_hash,
                "recommendationClass": candidate.recommendation_class,
                "evidenceLevel": candidate.evidence_level,
                "sourceActionClassification": candidate.source_action_classification,
                "evidenceRole": "supporting_context",
            }
        )
        criterion["evidenceIds"].append(evidence_records[-1]["id"])
    return criterion, evidence_records
