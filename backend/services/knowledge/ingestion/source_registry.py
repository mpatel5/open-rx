"""Governed authoritative source registry for clinical knowledge ingestion."""

from __future__ import annotations

from typing import Any, Literal

AuthoritativeSourceId = Literal["dailymed_spl"]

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
}


def get_registered_source(source_id: str) -> dict[str, Any] | None:
    return REGISTERED_SOURCES.get(source_id)


def assert_source_registered(source_id: str) -> dict[str, Any]:
    source = get_registered_source(source_id)
    if source is None:
        raise ValueError(f"Source {source_id!r} is not in the governed source registry.")
    return source
