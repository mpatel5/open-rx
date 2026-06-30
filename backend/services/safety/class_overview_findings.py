"""
Class overview therapeutic, off-label, and contextual safety findings.

Uses ingested ClinicalKey class overview catalogs (paraphrased drafts; validate in Lexicomp).
"""

from __future__ import annotations

import re

from backend.reference_db import (
    load_class_overview_safety_catalog,
    load_class_overview_therapeutic_catalog,
)
from backend.services.findings.emitter import emit_catalog_rule_finding
from backend.services.safety.class_overview_match import matching_class_entries


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug[:80] or "indication"


def _med_display_name(med: dict) -> str:
    return med.get("raw_name") or med.get("generic_name") or "Medication"


def _patient_has_renal_context(patient: dict) -> bool:
    labs = patient.get("labs") or {}
    egfr = labs.get("egfr")
    if egfr is not None and float(egfr) < 60:
        return True
    conditions = " ".join(patient.get("conditions") or []).lower()
    return any(token in conditions for token in ("renal", "ckd", "kidney", "dialysis", "nephro"))


def _patient_has_hepatic_context(patient: dict) -> bool:
    conditions = " ".join(patient.get("conditions") or []).lower()
    return any(
        token in conditions
        for token in ("cirrhosis", "hepatic", "liver", "child-pugh", "ascites")
    )


def _patient_is_geriatric(patient: dict) -> bool:
    age = patient.get("age")
    return age is not None and int(age) >= 65


def _patient_has_hyperkalemia_risk(patient: dict) -> bool:
    labs = patient.get("labs") or {}
    potassium = labs.get("potassium")
    if potassium is not None and float(potassium) >= 5.0:
        return True
    conditions = " ".join(patient.get("conditions") or []).lower()
    return "hyperkalemia" in conditions


def _patient_is_pregnant(patient: dict) -> bool:
    if patient.get("pregnant") is True:
        return True
    conditions = " ".join(patient.get("conditions") or []).lower()
    return "pregnan" in conditions


def _safety_topic_matches_patient(topic: dict, patient: dict) -> bool:
    title = f"{topic.get('topic') or ''} {topic.get('summary') or ''}".lower()
    if "renal" in title and _patient_has_renal_context(patient):
        return True
    if "hepatic" in title and _patient_has_hepatic_context(patient):
        return True
    if "geriatric" in title and _patient_is_geriatric(patient):
        return True
    if "hyperkalemia" in title and _patient_has_hyperkalemia_risk(patient):
        return True
    if "pregnan" in title and _patient_is_pregnant(patient):
        return True
    return False


def _status_severity(status_hint: str) -> str:
    if status_hint == "off_label_not_recommended":
        return "moderate"
    if status_hint == "off_label_recommended":
        return "low"
    return "low"


def _status_recommendation(status_hint: str, indication: str, class_name: str) -> str:
    if status_hint == "off_label_not_recommended":
        return (
            f"Class overview marks {indication} as off-label not recommended for one or more "
            f"{class_name} agents; review labeled alternatives."
        )
    if status_hint == "off_label_recommended":
        return (
            f"Off-label use for {indication} is documented for some {class_name} agents; "
            "confirm indication and monitor per guideline."
        )
    return f"Labeled indication for {class_name}: {indication}."


def _emit_therapeutic_finding(
    *,
    med: dict,
    class_entry: dict,
    indication_entry: dict,
    catalog: dict,
) -> dict:
    class_name = class_entry.get("display_name") or class_entry.get("class_id")
    indication = indication_entry.get("indication_text") or "Indication"
    status_hint = indication_entry.get("status_hint") or "labeled"
    clinical_note = indication_entry.get("clinical_note") or indication_entry.get("source_line") or indication

    rule = {
        "rule_id": f"{class_entry['class_id']}__{_slug(indication)}",
        "severity": _status_severity(status_hint),
        "source": f"Class overview ({class_name})",
        "citation": (
            f"Therapeutic use table from {class_name} class overview; "
            "validate off-label status in Lexicomp."
        ),
    }
    return emit_catalog_rule_finding(
        category="therapeutic_use",
        rule=rule,
        catalog=catalog,
        engine="class_overview",
        match_type="class_overview_therapeutic",
        recommendation=_status_recommendation(status_hint, indication, class_name),
        rationale=clinical_note,
        severity=_status_severity(status_hint),
        medication=_med_display_name(med),
        legacy_finding_type="therapeutic_use",
        legacy_fields={
            "class_id": class_entry.get("class_id"),
            "class_name": class_name,
            "indication_text": indication,
            "status_hint": status_hint,
            "source": rule["source"],
        },
        extra={
            "class_id": class_entry.get("class_id"),
            "indication_text": indication,
            "status_hint": status_hint,
        },
    )


def _emit_dosing_flag_finding(
    *,
    med: dict,
    class_entry: dict,
    flag: dict,
    catalog: dict,
) -> dict:
    class_name = class_entry.get("display_name") or class_entry.get("class_id")
    adjustment_type = flag.get("adjustment_type") or "impairment"
    note = flag.get("clinical_note") or flag.get("note") or (
        f"{class_name} includes {adjustment_type} impairment dosing adjustments."
    )
    rule = {
        "rule_id": f"{class_entry['class_id']}__{adjustment_type}_dosing_flag",
        "severity": "moderate",
        "source": f"Class overview ({class_name})",
        "citation": f"Dosing adjustment row in {class_name} therapeutic use table.",
    }
    return emit_catalog_rule_finding(
        category="dose_adjustment",
        rule=rule,
        catalog=catalog,
        engine="class_overview",
        match_type="class_overview_dosing_flag",
        recommendation=(
            f"Review {adjustment_type} dosing guidance for {_med_display_name(med)} "
            f"({class_name}); class overview notes impairment-specific adjustments."
        ),
        rationale=note,
        severity="moderate",
        medication=_med_display_name(med),
        legacy_finding_type="class_overview_dosing",
        legacy_fields={
            "class_id": class_entry.get("class_id"),
            "adjustment_type": adjustment_type,
            "source": rule["source"],
        },
        extra={"class_id": class_entry.get("class_id"), "adjustment_type": adjustment_type},
    )


def _emit_safety_topic_finding(
    *,
    med: dict,
    class_entry: dict,
    topic: dict,
    catalog: dict,
) -> dict:
    class_name = class_entry.get("display_name") or class_entry.get("class_id")
    title = (topic.get("topic") or "Safety issue").strip()
    summary = topic.get("paraphrased_summary") or topic.get("summary") or title
    rule = {
        "rule_id": f"{class_entry['class_id']}__{_slug(title)}",
        "severity": "moderate",
        "source": f"Class overview ({class_name})",
        "citation": f"Safety issue from {class_name} class overview.",
    }
    return emit_catalog_rule_finding(
        category="class_safety",
        rule=rule,
        catalog=catalog,
        engine="class_overview",
        match_type="class_overview_safety",
        recommendation=f"Review {title.lower()} considerations for {_med_display_name(med)}.",
        rationale=summary[:400],
        severity="moderate",
        medication=_med_display_name(med),
        legacy_finding_type="class_overview_safety",
        legacy_fields={
            "class_id": class_entry.get("class_id"),
            "topic": title,
            "source": rule["source"],
        },
        extra={"class_id": class_entry.get("class_id"), "topic": title},
    )


def _overall_severity(findings: list[dict]) -> str:
    if not findings:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1}
    return max(
        findings,
        key=lambda item: priority.get(item.get("severity", "low"), 0),
    ).get("severity", "low")


def build_class_overview_report(
    medications: list[dict],
    patient: dict | None = None,
) -> dict:
    patient = patient or {}
    therapeutic_catalog = load_class_overview_therapeutic_catalog()
    safety_catalog = load_class_overview_safety_catalog()
    therapeutic_entries = therapeutic_catalog.get("entries") or []
    safety_entries = safety_catalog.get("entries") or []

    findings: list[dict] = []
    seen_rule_ids: set[str] = set()

    for med in medications:
        if med.get("status") and med.get("status") != "found":
            continue

        for class_entry in matching_class_entries(med, therapeutic_entries):
            for indication in class_entry.get("off_label_entries") or []:
                status = indication.get("status_hint") or "labeled"
                if status == "labeled":
                    continue
                rule_id = f"{class_entry['class_id']}__{_slug(indication.get('indication_text', ''))}"
                if rule_id in seen_rule_ids:
                    continue
                seen_rule_ids.add(rule_id)
                findings.append(
                    _emit_therapeutic_finding(
                        med=med,
                        class_entry=class_entry,
                        indication_entry=indication,
                        catalog=therapeutic_catalog,
                    )
                )

            for flag in class_entry.get("dosing_adjustment_flags") or []:
                adjustment_type = flag.get("adjustment_type")
                if adjustment_type == "renal" and not _patient_has_renal_context(patient):
                    continue
                if adjustment_type == "hepatic" and not _patient_has_hepatic_context(patient):
                    continue
                rule_id = f"{class_entry['class_id']}__{adjustment_type}_dosing_flag"
                if rule_id in seen_rule_ids:
                    continue
                seen_rule_ids.add(rule_id)
                findings.append(
                    _emit_dosing_flag_finding(
                        med=med,
                        class_entry=class_entry,
                        flag=flag,
                        catalog=therapeutic_catalog,
                    )
                )

        safety_matches = matching_class_entries(med, safety_entries)
        safety_topics_added = 0
        for class_entry in safety_matches:
            for topic in class_entry.get("topics") or []:
                if safety_topics_added >= 2:
                    break
                if not _safety_topic_matches_patient(topic, patient):
                    continue
                rule_id = f"{class_entry['class_id']}__{_slug(topic.get('topic') or '')}"
                if rule_id in seen_rule_ids:
                    continue
                seen_rule_ids.add(rule_id)
                findings.append(
                    _emit_safety_topic_finding(
                        med=med,
                        class_entry=class_entry,
                        topic=topic,
                        catalog=safety_catalog,
                    )
                )
                safety_topics_added += 1

    return {
        "class_overview_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": findings,
        "coverage_note": (
            "Class overview findings use ingested ClinicalKey therapeutic and safety tables. "
            "Off-label flags and safety topics are patient-context filtered; validate in Lexicomp."
        ),
    }


def class_overview_finding_count(report: dict | None) -> int:
    return len((report or {}).get("findings") or [])
