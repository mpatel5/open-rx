"""
OpenRx Module: Safety Report Formatter

HARDCODED
----------
• Priority labels, patient context key-lab display, recommendation clipping

DYNAMIC
-------
• Resolves finding_refs from findings_catalog for console and structured output
"""

from __future__ import annotations

from backend.services.reports.clinical_text import format_recommendation
from backend.services.reports.executive_summary import build_executive_summary, format_immediate_action
from backend.services.reports.finding_catalog import resolve_finding
from backend.services.reports.safety_issues import PRIORITY_RANK, build_medication_safety_report

PRIORITY_LABELS = {
    "high": "HIGH",
    "moderate": "MODERATE",
    "low": "LOW",
}

KEY_LAB_LABELS = (
    ("egfr", "eGFR"),
    ("creatinine", "creatinine"),
    ("potassium", "potassium"),
    ("inr", "INR"),
)


def _format_patient_line(patient: dict) -> str | None:
    name = patient.get("name")
    age = patient.get("age")
    sex = patient.get("sex")
    if not any([name, age, sex]):
        return None

    parts: list[str] = []
    if name:
        parts.append(str(name))
    if age is not None and sex:
        suffix = "F" if str(sex).lower().startswith("f") else "M"
        parts.append(f"{age}{suffix}")
    elif age is not None:
        parts.append(str(age))
    elif sex:
        parts.append(str(sex).title())
    return ", ".join(parts)


def build_patient_context(patient: dict | None) -> dict:
    patient = patient or {}
    labs = patient.get("labs") or {}
    lab_parts = []
    for key, label in KEY_LAB_LABELS:
        value = labs.get(key)
        if value is not None:
            if isinstance(value, float) and value == int(value):
                value = int(value)
            lab_parts.append(f"{label} {value}")

    conditions = [item for item in (patient.get("conditions") or []) if item]

    return {
        "patient_line": _format_patient_line(patient),
        "pregnant": patient.get("pregnant"),
        "conditions": conditions,
        "labs": lab_parts,
    }


def _sort_findings(findings: list[dict]) -> list[dict]:
    return sorted(
        findings,
        key=lambda item: (
            PRIORITY_RANK.get(item.get("priority"), 0),
            item.get("headline") or "",
        ),
        reverse=True,
    )


def _format_recommendation_block(text: str | None) -> list[str]:
    if not text:
        return []
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if len(lines) <= 1:
        return [format_recommendation(text)]
    return [format_recommendation(line) for line in lines]


def _resolve_medications_from_catalog(
    pipeline_result: dict,
) -> tuple[list[dict], dict]:
    catalog = pipeline_result.get("findings_catalog") or {}
    med_report = pipeline_result.get("medication_safety_report") or {}

    if catalog and med_report.get("medications"):
        medications = []
        for med in med_report.get("medications") or []:
            findings = []
            for finding_ref in med.get("finding_refs") or []:
                finding = resolve_finding(catalog, finding_ref)
                if not finding:
                    continue
                findings.append({
                    "headline": finding.get("headline"),
                    "clinical_reason": finding.get("clinical_reason"),
                    "recommendation": finding.get("recommendation"),
                    "priority": finding.get("priority"),
                    "finding_id": finding.get("finding_id"),
                    "evidence": finding.get("evidence_sources") or [],
                    "therapeutic_alternatives": finding.get("therapeutic_alternatives") or [],
                })
            medications.append({
                "medication": med.get("display_name") or med.get("medication"),
                "overall_severity": med.get("overall_severity"),
                "overall_priority": med.get("overall_priority"),
                "finding_refs": med.get("finding_refs") or [],
                "findings": _sort_findings(findings),
            })
        return medications, {
            "title": med_report.get("title", "Medication Safety Summary"),
            "overall_severity": med_report.get("overall_severity"),
            "medication_count": med_report.get("medication_count", 0),
            "finding_count": med_report.get("finding_count", 0),
        }

    med_report = build_medication_safety_report(
        pipeline_result.get("contraindication_report"),
        pipeline_result.get("dose_adjustment_report"),
        pipeline_result.get("allergy_report"),
        pipeline_result.get("interaction_report"),
        medications=pipeline_result.get("medications"),
        patient=pipeline_result.get("patient"),
    )
    medications = []
    for med in med_report.get("medications") or []:
        findings = []
        for finding in _sort_findings(med.get("findings") or []):
            findings.append({
                "headline": finding.get("headline"),
                "clinical_reason": finding.get("clinical_reason"),
                "recommendation": finding.get("recommendation"),
                "priority": finding.get("priority"),
                "finding_id": finding.get("issue_id"),
                "evidence": finding.get("evidence_sources") or [],
                "therapeutic_alternatives": finding.get("therapeutic_alternatives") or [],
            })
        medications.append({
            "medication": med.get("display_name") or med.get("medication"),
            "overall_severity": med.get("overall_severity"),
            "overall_priority": med.get("overall_priority"),
            "findings": findings,
        })
    return medications, {
        "title": med_report.get("title", "Medication Safety Summary"),
        "overall_severity": med_report.get("overall_severity"),
        "medication_count": med_report.get("medication_count", 0),
        "finding_count": med_report.get("finding_count", 0),
    }


def build_medication_safety_summary(pipeline_result: dict) -> dict:
    """Structured summary suitable for UI or text rendering."""
    medications, med_meta = _resolve_medications_from_catalog(pipeline_result)
    executive_summary = pipeline_result.get("executive_summary") or build_executive_summary(
        findings_catalog=pipeline_result.get("findings_catalog"),
        contraindication_report=pipeline_result.get("contraindication_report"),
        dose_adjustment_report=pipeline_result.get("dose_adjustment_report"),
        allergy_report=pipeline_result.get("allergy_report"),
        interaction_report=pipeline_result.get("interaction_report"),
        optimization_report=pipeline_result.get("optimization_report"),
        pill_burden_report=pipeline_result.get("pill_burden_report"),
        medications=pipeline_result.get("medications"),
    )
    patient_context = build_patient_context(pipeline_result.get("patient"))

    return {
        "title": med_meta["title"],
        "executive_summary": executive_summary,
        "patient_context": patient_context,
        "findings_catalog": pipeline_result.get("findings_catalog") or {},
        "overall_severity": med_meta["overall_severity"],
        "medication_count": med_meta["medication_count"],
        "finding_count": med_meta["finding_count"],
        "medications": medications,
    }


def _format_executive_summary_block(summary: dict) -> list[str]:
    exec_summary = summary.get("executive_summary") or {}
    catalog = summary.get("findings_catalog") or {}
    lines = [
        "Executive Summary",
        "=================",
        "",
    ]

    score_display = exec_summary.get("optimization_score_display")
    score_category = exec_summary.get("score_category")
    if score_display:
        title = exec_summary.get("optimization_score_title", "Medication Optimization Score")
        lines.append(f"{title}: {score_display}")
        if score_category:
            lines.append(score_category)
        lines.append("")

    overall_risk = exec_summary.get("overall_risk_label") or exec_summary.get("overall_risk")
    if overall_risk:
        lines.append(f"Overall Risk: {overall_risk}")
        lines.append("")

    action_refs = exec_summary.get("immediate_action_refs") or []
    legacy_actions = exec_summary.get("immediate_actions") or []
    if action_refs or legacy_actions:
        lines.append("Immediate Actions")
        if action_refs:
            for finding_ref in action_refs:
                finding = resolve_finding(catalog, finding_ref) or {}
                display = finding.get("display_name") or finding.get("medication") or finding_ref
                lines.append(f"  • {format_immediate_action(display, finding)}")
        else:
            for item in legacy_actions:
                action = item.get("action") if isinstance(item, dict) else item
                lines.append(f"  • {action}")
        lines.append("")

    guideline = exec_summary.get("guideline_optimization") or {}
    if guideline.get("status") == "not_enabled":
        lines.append("Guideline Optimization: Not enabled in this build")
        lines.append("")

    counts = exec_summary.get("issue_counts") or {}
    if counts:
        lines.append(f"Major Drug Interactions: {counts.get('interactions', 0)}")
        lines.append(f"Contraindications: {counts.get('contraindications', 0)}")
        lines.append(f"Allergy Conflicts: {counts.get('allergy_conflicts', 0)}")
        lines.append(f"Dose Adjustments: {counts.get('dose_adjustments', 0)}")
        lines.append("")

    pill_burden = exec_summary.get("pill_burden") or {}
    if pill_burden.get("display"):
        lines.append(f"Estimated Pill Burden: {pill_burden['display']}")
        schedule = pill_burden.get("daily_schedule") or {}
        if any(schedule.values()):
            lines.append(f"  Morning: {schedule.get('morning', 0)}")
            lines.append(f"  Afternoon: {schedule.get('afternoon', 0)}")
            lines.append(f"  Evening: {schedule.get('evening', 0)}")
        lines.append("")

    return lines


def format_medication_safety_summary(pipeline_result: dict) -> str:
    """Render a physician-readable text report."""
    summary = build_medication_safety_summary(pipeline_result)
    lines: list[str] = []

    patient_context = summary.get("patient_context") or {}
    if patient_context.get("patient_line"):
        lines.append(f"Patient: {patient_context['patient_line']}")
    if patient_context.get("pregnant") is True:
        lines.append("Pregnant: Yes")
    elif patient_context.get("pregnant") is False:
        lines.append("Pregnant: No")
    if patient_context.get("conditions"):
        lines.append(f"Key conditions: {', '.join(patient_context['conditions'])}")
    if patient_context.get("labs"):
        lines.append(f"Key labs: {', '.join(patient_context['labs'])}")
    if lines:
        lines.append("")

    lines.extend(_format_executive_summary_block(summary))

    lines.extend([
        summary["title"],
        "=" * len(summary["title"]),
        "",
    ])

    if not summary.get("medications"):
        lines.append("No medication safety issues identified.")
        return "\n".join(lines)

    for item in summary["medications"]:
        lines.append(item["medication"])
        for finding in item["findings"]:
            priority = PRIORITY_LABELS.get(finding.get("priority") or "low", "LOW")
            lines.append(f"  [{priority}] {finding['headline']}")
            if finding.get("clinical_reason"):
                lines.append(f"  Why: {finding['clinical_reason']}")
            for rec_line in _format_recommendation_block(finding.get("recommendation")):
                lines.append(f"  Recommendation: {rec_line}")
            for alt in finding.get("therapeutic_alternatives") or []:
                lines.append(f"  Alternative: {alt.get('suggestion')}")
                if alt.get("caution"):
                    lines.append(f"    Note: {alt['caution']}")
            if finding.get("evidence"):
                lines.append(f"  Evidence: {', '.join(finding['evidence'])}")
            lines.append("")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
