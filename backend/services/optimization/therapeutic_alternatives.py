"""
OpenRx Module: Therapeutic Alternatives

HARDCODED
----------
• Rule matching logic (finding type, ingredient/class, pregnancy, eGFR, allergy text)
• Suggestion template formatting ({medication}, {egfr})

CURATED
-------
• data/reference/therapeutic_alternatives/therapeutic_alternatives.json

DYNAMIC
-------
• Patient context and safety findings at runtime (which rules fire)

NOT ENABLED
-----------
• Full guideline-directed therapy comparison (ADA/ACC/KDIGO) — extend JSON, not Python
"""

from __future__ import annotations

from backend.reference_db import load_therapeutic_alternatives_catalog
from backend.services.normalization.matcher import med_classes


def _normalize(value: str | None) -> str:
    return (value or "").strip().lower()


def _medication_blob(medication: str, display_name: str | None, drug_classes: list[str]) -> str:
    parts = [_normalize(medication), _normalize(display_name or "")]
    parts.extend(_normalize(item) for item in drug_classes if item)
    return " ".join(part for part in parts if part)


def _matches_keywords(blob: str, keywords: list[str]) -> bool:
    if not keywords:
        return True
    return any(_normalize(keyword) in blob for keyword in keywords if keyword)


def _format_template(template: str, *, medication: str, egfr: float | None) -> str:
    values = {
        "medication": medication,
        "egfr": f"{egfr:g}" if egfr is not None else "unknown",
    }
    try:
        return template.format(**values)
    except KeyError:
        return template


def _build_alternative_entry(
    alt: dict,
    *,
    medication_label: str,
    egfr: float | None,
) -> dict:
    suggestion = alt.get("suggestion")
    if not suggestion and alt.get("suggestion_template"):
        suggestion = _format_template(
            alt["suggestion_template"],
            medication=medication_label,
            egfr=egfr,
        )
    entry = {
        "alternative": alt.get("alternative"),
        "suggestion": suggestion or "",
        "context": alt.get("context"),
    }
    if alt.get("caution"):
        entry["caution"] = alt["caution"]
    if alt.get("reference_url"):
        entry["reference_url"] = alt["reference_url"]
    return entry


def _rule_matches(
    rule: dict,
    *,
    finding: dict,
    medication: str,
    display_name: str,
    drug_classes: list[str],
    patient: dict | None,
    egfr: float | None,
) -> bool:
    finding_type = finding.get("finding_type") or ""
    allowed_types = rule.get("finding_types") or []
    if allowed_types and finding_type not in allowed_types:
        return False

    blob = _medication_blob(medication, display_name, drug_classes)
    ingredient_keywords = rule.get("ingredient_keywords") or []
    rxclass_keywords = rule.get("rxclass_keywords") or []
    if ingredient_keywords or rxclass_keywords:
        ingredient_match = (
            _matches_keywords(blob, ingredient_keywords) if ingredient_keywords else False
        )
        class_match = (
            _matches_keywords(blob, rxclass_keywords) if rxclass_keywords else False
        )
        if ingredient_keywords and rxclass_keywords:
            if not (ingredient_match or class_match):
                return False
        elif ingredient_keywords and not ingredient_match:
            return False
        elif rxclass_keywords and not class_match:
            return False

    if rule.get("requires_pregnant") and not (patient or {}).get("pregnant"):
        return False

    egfr_lt = rule.get("requires_egfr_lt")
    if egfr_lt is not None:
        if egfr is None or egfr >= float(egfr_lt):
            return False

    allergy_keywords = rule.get("allergy_keywords") or []
    if allergy_keywords:
        allergy_text = _normalize(finding.get("clinical_reason") or finding.get("reason") or "")
        if not _matches_keywords(allergy_text, allergy_keywords):
            return False

    return True


def suggest_therapeutic_alternatives(
    finding: dict,
    *,
    medication: str,
    display_name: str | None = None,
    drug_classes: list[str] | None = None,
    patient: dict | None = None,
    egfr: float | None = None,
    catalog: dict | None = None,
) -> list[dict]:
    """Return curated swap suggestions for a safety finding."""
    catalog = catalog or load_therapeutic_alternatives_catalog()
    display = display_name or medication
    classes = drug_classes or []
    suggestions: list[dict] = []
    seen: set[tuple[str | None, str]] = set()

    for rule in catalog.get("rules") or []:
        if not _rule_matches(
            rule,
            finding=finding,
            medication=medication,
            display_name=display,
            drug_classes=classes,
            patient=patient,
            egfr=egfr,
        ):
            continue

        for alt in rule.get("alternatives") or []:
            entry = _build_alternative_entry(
                alt,
                medication_label=display,
                egfr=egfr,
            )
            key = (entry.get("alternative"), entry.get("suggestion") or "")
            if not entry.get("suggestion") or key in seen:
                continue
            seen.add(key)
            entry["rule_id"] = rule.get("rule_id")
            suggestions.append(entry)

    return suggestions


def drug_classes_for_medication(
    medication: str,
    medications: list[dict] | None,
) -> list[str]:
    med_key = _normalize(medication)
    for med in medications or []:
        if med.get("status") not in (None, "found"):
            continue
        names = {
            _normalize(med.get("generic_name")),
            _normalize(med.get("raw_name")),
        }
        names.update(_normalize(item) for item in (med.get("related") or {}).get("IN") or [])
        if med_key in names or any(med_key in name or name in med_key for name in names if name):
            return list(med_classes(med))
    return []


def attach_therapeutic_alternatives_to_finding(
    finding: dict,
    *,
    medication: str,
    display_name: str | None = None,
    medications: list[dict] | None = None,
    patient: dict | None = None,
    egfr: float | None = None,
    catalog: dict | None = None,
) -> None:
    alternatives = suggest_therapeutic_alternatives(
        finding,
        medication=medication,
        display_name=display_name,
        drug_classes=drug_classes_for_medication(medication, medications),
        patient=patient,
        egfr=egfr,
        catalog=catalog,
    )
    if alternatives:
        finding["therapeutic_alternatives"] = alternatives
