"""Governed patient education resources for substance-related risk reports."""

from backend.services.knowledge.sources.patient_education.resource_provider import (
    collect_patient_education_concepts,
    enrich_patient_education_resource,
    resolve_patient_education_resources,
    serialize_patient_education_resource,
)

__all__ = [
    "collect_patient_education_concepts",
    "enrich_patient_education_resource",
    "resolve_patient_education_resources",
    "serialize_patient_education_resource",
]
