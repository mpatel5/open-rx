"""
Evidence domain and authoritative-source constants for finding provenance.

Domains are clinical evidence areas. Authoritative sources are plural per domain.
JSON catalogs may route/normalize/score/test; they are not authoritative clinical evidence.
"""

from __future__ import annotations

from typing import Any


class EvidenceDomain:
    MEDICATION_SAFETY = "Medication Safety"
    REPRODUCTIVE_SAFETY = "Reproductive Safety"
    GUIDELINE_OPTIMIZATION = "Guideline Optimization"
    PHARMACOGENOMICS = "Pharmacogenomics"
    COST = "Cost"
    PATIENT_EDUCATION = "Patient Education"


class EvidenceSource:
    DAILYMED = "DailyMed"
    MOTHERTOBABY = "MotherToBaby"
    LACTMED = "LactMed"
    TERIS = "TERIS"
    CPIC = "CPIC"
    COST_PLUS = "Cost Plus Drugs"
    CMS = "CMS"
    MEDLINEPLUS = "MedlinePlus"
    ACC_AHA = "ACC/AHA"
    AGS_BEERS = "AGS Beers Criteria"
    KDIGO = "KDIGO"
    ADA = "ADA"


# Category / legacy finding_type → evidence domain
CATEGORY_TO_DOMAIN: dict[str, str] = {
    "allergy": EvidenceDomain.MEDICATION_SAFETY,
    "allergy_conflict": EvidenceDomain.MEDICATION_SAFETY,
    "allergy_caution": EvidenceDomain.MEDICATION_SAFETY,
    "interaction": EvidenceDomain.MEDICATION_SAFETY,
    "contraindication": EvidenceDomain.MEDICATION_SAFETY,
    "renal_dose": EvidenceDomain.MEDICATION_SAFETY,
    "renal_dose_adjustment": EvidenceDomain.MEDICATION_SAFETY,
    "renal_impairment": EvidenceDomain.MEDICATION_SAFETY,
    "hepatic_dose": EvidenceDomain.MEDICATION_SAFETY,
    "geriatric_safety": EvidenceDomain.MEDICATION_SAFETY,
    "deprescribing": EvidenceDomain.MEDICATION_SAFETY,
    "pregnancy": EvidenceDomain.REPRODUCTIVE_SAFETY,
    "pregnancy_safety": EvidenceDomain.REPRODUCTIVE_SAFETY,
    "lactation": EvidenceDomain.REPRODUCTIVE_SAFETY,
    "lactation_safety": EvidenceDomain.REPRODUCTIVE_SAFETY,
    "guideline_gap": EvidenceDomain.GUIDELINE_OPTIMIZATION,
    "guideline_optimization": EvidenceDomain.GUIDELINE_OPTIMIZATION,
    "pharmacogenomics": EvidenceDomain.PHARMACOGENOMICS,
    "pgx": EvidenceDomain.PHARMACOGENOMICS,
    "cost": EvidenceDomain.COST,
    "patient_education": EvidenceDomain.PATIENT_EDUCATION,
}

# Match types that imply a specific authoritative source
MATCH_TYPE_TO_SOURCE: dict[str, str] = {
    "mothertobaby_record": EvidenceSource.MOTHERTOBABY,
    "lactmed_record": EvidenceSource.LACTMED,
    "dailymed_pregnancy": EvidenceSource.DAILYMED,
    "medlineplus_pregnancy": EvidenceSource.MEDLINEPLUS,
    "dailymed_label": EvidenceSource.DAILYMED,
    "label_lactation": EvidenceSource.DAILYMED,
    "label_contraindication": EvidenceSource.DAILYMED,
    "openfda_label": EvidenceSource.DAILYMED,
    "interaction": EvidenceSource.DAILYMED,
    "allergy_conflict": EvidenceSource.DAILYMED,
    "allergy_caution": EvidenceSource.DAILYMED,
    "ingredient": EvidenceSource.DAILYMED,
    "ingredient_rxcui": EvidenceSource.DAILYMED,
    "medlineplus_allergy": EvidenceSource.MEDLINEPLUS,
}

ENGINE_TO_DOMAIN: dict[str, str] = {
    "allergies": EvidenceDomain.MEDICATION_SAFETY,
    "interactions": EvidenceDomain.MEDICATION_SAFETY,
    "contraindications": EvidenceDomain.MEDICATION_SAFETY,
    "renal_dosing": EvidenceDomain.MEDICATION_SAFETY,
    "hepatic_dosing": EvidenceDomain.MEDICATION_SAFETY,
    "geriatric_safety": EvidenceDomain.MEDICATION_SAFETY,
    "deprescribing": EvidenceDomain.MEDICATION_SAFETY,
    "medication_safety": EvidenceDomain.MEDICATION_SAFETY,
    "pregnancy_dosing": EvidenceDomain.REPRODUCTIVE_SAFETY,
    "lactation": EvidenceDomain.REPRODUCTIVE_SAFETY,
    "guidelines": EvidenceDomain.GUIDELINE_OPTIMIZATION,
    "cost": EvidenceDomain.COST,
    "pharmacogenomics": EvidenceDomain.PHARMACOGENOMICS,
}


def infer_evidence_domain(
    category: str | None,
    *,
    engine: str | None = None,
    match_type: str | None = None,
    legacy_finding_type: str | None = None,
) -> str | None:
    for key in (category, legacy_finding_type):
        if key and key in CATEGORY_TO_DOMAIN:
            return CATEGORY_TO_DOMAIN[key]
    if engine and engine in ENGINE_TO_DOMAIN:
        return ENGINE_TO_DOMAIN[engine]
    match = (match_type or "").lower()
    if match in {
        "mothertobaby_record",
        "lactmed_record",
        "dailymed_pregnancy",
        "medlineplus_pregnancy",
        "label_lactation",
        "pregnancy_dose_rule",
        "lactation_rule",
    }:
        return EvidenceDomain.REPRODUCTIVE_SAFETY
    if match in {"guideline_rag", "guideline_optimizer_rule"}:
        return EvidenceDomain.GUIDELINE_OPTIMIZATION
    return None


def _source_from_text(value: str | None) -> str | None:
    text = (value or "").strip().lower()
    if not text:
        return None
    if "dailymed" in text or "fda label" in text or text == "fda" or "openfda" in text:
        return EvidenceSource.DAILYMED
    if "mothertobaby" in text or "mother to baby" in text:
        return EvidenceSource.MOTHERTOBABY
    if "lactmed" in text:
        return EvidenceSource.LACTMED
    if "teris" in text:
        return EvidenceSource.TERIS
    if "cpic" in text:
        return EvidenceSource.CPIC
    if "costplus" in text or "cost plus" in text:
        return EvidenceSource.COST_PLUS
    if text == "cms" or "cms " in text or "medicare" in text:
        return EvidenceSource.CMS
    if "medlineplus" in text or "medline plus" in text:
        return EvidenceSource.MEDLINEPLUS
    if "beers" in text:
        return EvidenceSource.AGS_BEERS
    if "kdigo" in text:
        return EvidenceSource.KDIGO
    if "ada" in text and ("diabetes" in text or "american diabetes" in text or text == "ada"):
        return EvidenceSource.ADA
    if "acc" in text or "aha" in text:
        return EvidenceSource.ACC_AHA
    return None


def _source_from_url(url: str | None) -> str | None:
    text = (url or "").strip().lower()
    if not text:
        return None
    if "dailymed" in text:
        return EvidenceSource.DAILYMED
    if "mothertobaby" in text:
        return EvidenceSource.MOTHERTOBABY
    if "lactmed" in text or "nbk501922" in text:
        return EvidenceSource.LACTMED
    if "medlineplus" in text:
        return EvidenceSource.MEDLINEPLUS
    if "costplusdrugs" in text:
        return EvidenceSource.COST_PLUS
    if "cpicpgx" in text or "cpic" in text:
        return EvidenceSource.CPIC
    if "cms.gov" in text:
        return EvidenceSource.CMS
    return None


def _is_supporting_evidence_item(item: Any) -> bool:
    """MedlinePlus patient-education rows are supporting unless marked primary."""
    if hasattr(item, "source"):
        source = getattr(item, "source", None)
        section = getattr(item, "section", None)
        url = getattr(item, "reference_url", None)
        role = str(getattr(item, "role", None) or "").lower()
    elif isinstance(item, dict):
        source = item.get("source")
        section = item.get("section")
        url = item.get("reference_url") or item.get("url")
        role = str(item.get("role") or "").lower()
    else:
        return False
    if role == "primary":
        return False
    if role in {"patient_education", "supporting"}:
        return True
    text = f"{source or ''} {section or ''} {url or ''}".lower()
    return "medlineplus" in text or "medline plus" in text or "patient drug information" in text


def infer_evidence_source(
    *,
    evidence_items: list[Any] | None = None,
    source_text: str | None = None,
    reference_url: str | None = None,
    match_type: str | None = None,
) -> str | None:
    match = (match_type or "").lower()
    if match in MATCH_TYPE_TO_SOURCE:
        return MATCH_TYPE_TO_SOURCE[match]

    for item in evidence_items or []:
        if _is_supporting_evidence_item(item):
            continue
        if hasattr(item, "source"):
            hit = _source_from_text(getattr(item, "source", None)) or _source_from_url(
                getattr(item, "reference_url", None)
            )
        elif isinstance(item, dict):
            hit = _source_from_text(item.get("source")) or _source_from_url(
                item.get("reference_url") or item.get("url")
            )
        else:
            hit = None
        if hit and hit != EvidenceSource.MEDLINEPLUS:
            return hit

    return (
        _source_from_text(source_text)
        or _source_from_url(reference_url)
    )


def resolve_evidence_provenance(
    *,
    category: str | None = None,
    engine: str | None = None,
    match_type: str | None = None,
    legacy_finding_type: str | None = None,
    evidence_items: list[Any] | None = None,
    reference_url: str | None = None,
    evidence_domain: str | None = None,
    evidence_source: str | None = None,
    evidence_document: str | None = None,
    evidence_version: str | None = None,
    evidence_url: str | None = None,
) -> dict[str, str | None]:
    """Fill provenance fields with sensible defaults; explicit values win."""
    items = evidence_items or []
    first = items[0] if items else None
    inferred_url = evidence_url or reference_url
    if not inferred_url and first is not None:
        if hasattr(first, "reference_url"):
            inferred_url = getattr(first, "reference_url", None)
        elif isinstance(first, dict):
            inferred_url = first.get("reference_url") or first.get("url")

    source_hint = None
    if first is not None:
        if hasattr(first, "source"):
            source_hint = getattr(first, "source", None)
        elif isinstance(first, dict):
            source_hint = first.get("source")

    domain = evidence_domain or infer_evidence_domain(
        category,
        engine=engine,
        match_type=match_type,
        legacy_finding_type=legacy_finding_type,
    )
    # Allergy findings default to DailyMed; MedlinePlus-only OR path may cite
    # MedlinePlus as primary (match_type medlineplus_allergy / explicit source).
    allergy_category = (category or legacy_finding_type or "").lower() in {
        "allergy",
        "allergy_conflict",
        "allergy_caution",
    }
    medlineplus_primary = (match_type or "").lower() in {
        "medlineplus_allergy",
        "medlineplus_pregnancy",
    }
    if allergy_category and not medlineplus_primary and evidence_source != EvidenceSource.MEDLINEPLUS:
        source = evidence_source or EvidenceSource.DAILYMED
        if source == EvidenceSource.MEDLINEPLUS:
            source = EvidenceSource.DAILYMED
    elif allergy_category and (
        medlineplus_primary or evidence_source == EvidenceSource.MEDLINEPLUS
    ):
        source = EvidenceSource.MEDLINEPLUS
    else:
        source = evidence_source or infer_evidence_source(
            evidence_items=items,
            source_text=source_hint,
            reference_url=inferred_url,
            match_type=match_type,
        )
        if source == EvidenceSource.MEDLINEPLUS and evidence_source:
            source = evidence_source
        elif source == EvidenceSource.MEDLINEPLUS and not medlineplus_primary:
            source = infer_evidence_source(
                evidence_items=[
                    item for item in items if not _is_supporting_evidence_item(item)
                ],
                source_text=source_hint,
                reference_url=inferred_url,
                match_type=match_type,
            ) or evidence_source
    return {
        "evidence_domain": domain,
        "evidence_source": source,
        "evidence_document": evidence_document,
        "evidence_version": evidence_version,
        "evidence_url": inferred_url,
    }
