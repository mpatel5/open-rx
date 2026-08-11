"""Governed authoritative source registry for clinical knowledge ingestion."""

from __future__ import annotations

from typing import Any, Literal

AuthoritativeSourceId = Literal[
    "dailymed_spl",
    "clinical_guideline",
    "openfda_drug_label",
    "openfda_drug_event",
    "cdc_fda_guidance",
    "nida_screening_instrument",
    "samhsa_intervention_pathway",
    "fda_safety_communication",
    "samhsa_tip_publication",
    "samhsa_referral_resource",
]

REGISTERED_SOURCES: dict[str, dict[str, Any]] = {
    "dailymed_spl": {
        "source_id": "dailymed_spl",
        "display_name": "FDA DailyMed Structured Product Label",
        "role": "primary_clinical_label",
        "provenance_contract": "spl_document_identity_v1",
        "licensing_status": "public_domain_us_government",
        "conflict_policy": "clinical_policy_v1",
        "allowed_criterion_types": [
            "renal_contraindication",
            "renal_dose_adjustment",
            "contraindication",
            "drug_interaction",
        ],
    },
    "clinical_guideline": {
        "source_id": "clinical_guideline",
        "display_name": "Approved Society Clinical Guideline Document",
        "role": "guideline_optimizer_and_deprescribing",
        "provenance_contract": "guideline_document_identity_v1",
        "licensing_status": "source_specific_license_required",
        "conflict_policy": "clinical_policy_v1",
        "allowed_criterion_types": [
            "guideline_optimizer",
            "guideline_gap",
            "deprescribing",
            "geriatric_safety",
        ],
    },
    "openfda_drug_label": {
        "source_id": "openfda_drug_label",
        "display_name": "openFDA Drug Label API",
        "role": "label_discovery_and_candidate_evidence",
        "provenance_contract": "openfda_label_identity_v1",
        "licensing_status": "openfda_terms_of_use",
        "conflict_policy": "clinical_policy_v1",
        "allowed_criterion_types": ["substance_combination_safety"],
        "related_primary_source": "dailymed_spl",
        "runtime_patient_query_forbidden": True,
    },
    "openfda_drug_event": {
        "source_id": "openfda_drug_event",
        "display_name": "openFDA Drug Event API",
        "role": "research_only_safety_signal",
        "provenance_contract": "openfda_event_identity_v1",
        "licensing_status": "openfda_terms_of_use",
        "conflict_policy": "clinical_policy_v1",
        "allowed_products": ["safety_signal"],
        "eligible_for_runtime_detection": False,
        "runtime_patient_query_forbidden": True,
    },
    "cdc_fda_guidance": {
        "source_id": "cdc_fda_guidance",
        "display_name": "CDC/FDA Official Guidance Document",
        "role": "substance_related_guidance",
        "provenance_contract": "guideline_document_identity_v1",
        "licensing_status": "source_specific_license_required",
        "conflict_policy": "clinical_policy_v1",
        "allowed_criterion_types": ["substance_combination_safety", "guideline_recommendation"],
    },
    "nida_screening_instrument": {
        "source_id": "nida_screening_instrument",
        "display_name": "NIDA Screening Instrument Document",
        "role": "screening_instrument_registry",
        "provenance_contract": "screening_instrument_identity_v1",
        "licensing_status": "pending_license_review",
        "allowed_products": ["screening_instrument"],
        "emits_diagnosis": False,
    },
    "samhsa_intervention_pathway": {
        "source_id": "samhsa_intervention_pathway",
        "display_name": "SAMHSA Intervention Pathway Document",
        "role": "intervention_pathway_registry",
        "provenance_contract": "intervention_pathway_identity_v1",
        "licensing_status": "pending_license_review",
        "allowed_products": ["intervention_pathway"],
    },
    "fda_safety_communication": {
        "source_id": "fda_safety_communication",
        "display_name": "FDA Drug Safety Communication",
        "role": "substance_related_guidance",
        "provenance_contract": "guideline_document_identity_v1",
        "licensing_status": "public_domain_us_government",
        "allowed_criterion_types": ["substance_combination_safety", "guideline_recommendation"],
        "runtime_patient_query_forbidden": True,
    },
    "samhsa_tip_publication": {
        "source_id": "samhsa_tip_publication",
        "display_name": "SAMHSA TIP Publication",
        "role": "substance_related_guidance",
        "provenance_contract": "guideline_document_identity_v1",
        "licensing_status": "pending_license_review",
        "allowed_products": ["intervention_pathway", "guideline_recommendation"],
        "runtime_patient_query_forbidden": True,
    },
    "samhsa_referral_resource": {
        "source_id": "samhsa_referral_resource",
        "display_name": "SAMHSA External Referral Resource",
        "role": "referral_resource_registry",
        "provenance_contract": "external_resource_identity_v1",
        "licensing_status": "pending_license_review",
        "allowed_products": ["referral_resource"],
        "full_content_copy_optional": True,
        "runtime_patient_query_forbidden": True,
    },
}


def get_registered_source(source_id: str) -> dict[str, Any] | None:
    return REGISTERED_SOURCES.get(source_id)


def assert_source_registered(source_id: str) -> dict[str, Any]:
    source = get_registered_source(source_id)
    if source is None:
        raise ValueError(f"Source {source_id!r} is not in the governed source registry.")
    return source
