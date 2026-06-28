"""
Contraindication screening — RxClass + FDA label references (no hardcoded drug lists).

Rules live in contraindication_references.json. Medications are matched via RxNorm
drug classes; label excerpts are attached from cached DailyMed SPL when available.
"""

import json
from pathlib import Path

from backend.pipeline.allergy_conflicts import _get_ingredients, _normalize
from backend.pipeline.med_matching import find_meds_by_rxclass, regimen_has_all_rxclass_groups

_REFERENCES_FILE = Path(__file__).resolve().parents[1] / "data" / "contraindication_references.json"

def load_contraindication_rules() -> list[dict]:
    data = json.loads(_REFERENCES_FILE.read_text())
    return data.get("rules", [])


def _condition_hit(patient_conditions: list[str], keywords: list[str]) -> str | None:
    for condition in patient_conditions:
        condition_lower = _normalize(condition)
        for keyword in keywords:
            if keyword in condition_lower:
                return condition
    return None


def _label_excerpt_for_med(med: dict, section: str | None) -> tuple[str | None, str | None]:
    if not section:
        return None, None
    try:
        from backend.pipeline.allergy_conflicts import _get_label_sections_for_med

        sections = _get_label_sections_for_med(med)
        if sections.get("error"):
            return None, sections.get("_reference_url")
        texts = sections.get(section) or sections.get("warnings") or []
        if not texts:
            return None, sections.get("_reference_url")
        excerpt = texts[0][:280] if texts else None
        return excerpt, sections.get("_reference_url")
    except Exception:
        return None, None


def check_contraindications(medications: list[dict], patient: dict | None = None) -> dict:
    patient = patient or {}
    conditions = patient.get("conditions") or []
    age = patient.get("age")
    rules = load_contraindication_rules()

    flags = []
    seen = set()

    for rule in rules:
        if rule.get("min_age") and (age is None or age < rule["min_age"]):
            continue

        matched_condition = _condition_hit(conditions, rule.get("condition_keywords", []))
        if rule.get("condition_keywords") and not matched_condition:
            continue

        groups = rule.get("requires_all_rxclass_groups")
        if groups:
            if not regimen_has_all_rxclass_groups(medications, groups):
                continue
            key = (rule["rule_id"], "regimen")
            if key in seen:
                continue
            seen.add(key)
            flags.append({
                "rule_id": rule["rule_id"],
                "severity": rule["severity"],
                "matched_condition": matched_condition,
                "matched_medications": ["regimen pattern"],
                "reason": rule["reason"],
                "recommendation": rule["recommendation"],
                "source": rule.get("guideline", "Guideline + FDA label reference"),
                "reference_url": rule.get("reference_url"),
            })
            continue

        for med in find_meds_by_rxclass(medications, rule.get("rxclass_keywords") or []):
            key = (rule["rule_id"], med.get("rxcui"))
            if key in seen:
                continue
            seen.add(key)

            label_excerpt, ref_url = _label_excerpt_for_med(med, rule.get("label_section"))
            flags.append({
                "rule_id": rule["rule_id"],
                "severity": rule["severity"],
                "medication": med.get("generic_name") or med.get("raw_name"),
                "raw_name": med.get("raw_name"),
                "rxcui": med.get("rxcui"),
                "matched_condition": matched_condition,
                "matched_trigger": med.get("matched_rxclass"),
                "reason": rule["reason"],
                "recommendation": rule["recommendation"],
                "source": "RxClass + FDA label reference",
                "reference_url": ref_url or rule.get("reference_url"),
                "label_excerpt": label_excerpt,
            })

    severities = [item["severity"] for item in flags]
    overall = "none"
    if "high" in severities:
        overall = "high"
    elif "moderate" in severities:
        overall = "moderate"
    elif flags:
        overall = "low"

    return {
        "contraindication_count": len(flags),
        "overall_severity": overall,
        "contraindications": flags,
        "coverage_note": (
            "Contraindications matched via RxNorm drug classes and FDA label references — "
            "no hardcoded drug ingredient lists."
        ),
    }


# Re-export shared helpers used elsewhere in the pipeline.
from backend.pipeline.allergy_conflicts import _get_ingredients, _normalize  # noqa: E402,F401
