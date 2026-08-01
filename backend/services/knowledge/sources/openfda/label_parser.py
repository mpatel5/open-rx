"""openFDA label section field mapping — no clinical interpretation."""

from __future__ import annotations

from typing import Any

LABEL_SECTION_FIELDS = (
    "boxed_warning",
    "warnings",
    "warnings_and_cautions",
    "drug_interactions",
    "drug_abuse_and_dependence",
    "controlled_substance",
    "abuse",
    "dependence",
    "overdosage",
    "patient_counseling_information",
    "medication_guide",
)


def extract_label_sections(label_record: dict[str, Any]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    for field in LABEL_SECTION_FIELDS:
        value = label_record.get(field)
        if not value:
            continue
        if isinstance(value, list):
            sections[field] = [str(item).strip() for item in value if str(item).strip()]
        else:
            text = str(value).strip()
            if text:
                sections[field] = [text]
    return sections


def label_document_identifier(label_record: dict[str, Any]) -> str:
    openfda = label_record.get("openfda") or {}
    set_id = openfda.get("spl_set_id") or openfda.get("spl_id")
    if isinstance(set_id, list) and set_id:
        return str(set_id[0])
    if set_id:
        return str(set_id)
    return str(label_record.get("id") or "unknown_label")


def label_ingredient_names(label_record: dict[str, Any]) -> list[str]:
    openfda = label_record.get("openfda") or {}
    names = openfda.get("generic_name") or openfda.get("substance_name") or []
    if isinstance(names, str):
        return [names]
    return [str(item) for item in names if item]
