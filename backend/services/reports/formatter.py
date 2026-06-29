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

from backend.services.findings.presentation import format_ranked_detailed_sections, sort_catalog_refs_by_rank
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
    ("crcl", "CrCl"),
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


def build_patient_context(
    patient: dict | None,
    lab_assessment: dict | None = None,
) -> dict:
    patient = patient or {}
    labs = patient.get("labs") or {}
    lab_parts = []
    seen: set[str] = set()
    for key, label in KEY_LAB_LABELS:
        value = labs.get(key)
        if value is not None:
            if isinstance(value, float) and value == int(value):
                value = int(value)
            display = f"{label} {value}"
            lab_parts.append(display)
            seen.add(key)

    for item in (lab_assessment or {}).get("computed_labs") or []:
        display = item.get("display")
        lab_key = item.get("lab")
        if display and lab_key not in seen:
            lab_parts.append(display)
            seen.add(lab_key)

    conditions = [item for item in (patient.get("conditions") or []) if item]
    missing_labs = (lab_assessment or {}).get("missing_labs") or []

    return {
        "patient_line": _format_patient_line(patient),
        "pregnant": patient.get("pregnant"),
        "breastfeeding": patient.get("breastfeeding"),
        "pregnancy_trimester": patient.get("pregnancy_trimester"),
        "conditions": conditions,
        "labs": lab_parts,
        "missing_labs": [
            item.get("label") or item.get("lab")
            for item in missing_labs
            if item.get("label") or item.get("lab")
        ],
    }


def _sort_findings(findings: list[dict], *, rank_index: dict[str, int] | None = None) -> list[dict]:
    if rank_index:
        return sorted(
            findings,
            key=lambda item: (
                rank_index.get(item.get("finding_id") or "", len(rank_index)),
                -PRIORITY_RANK.get(item.get("priority"), 0),
            ),
        )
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
    exec_summary = pipeline_result.get("executive_summary") or {}
    rank_index = {
        finding_id: index
        for index, finding_id in enumerate(exec_summary.get("ranked_finding_refs") or [])
    }
    med_report = pipeline_result.get("medication_safety_report") or {}

    if catalog and med_report.get("medications"):
        medications = []
        for med in med_report.get("medications") or []:
            finding_refs = med.get("finding_refs") or []
            if rank_index:
                finding_refs = sort_catalog_refs_by_rank(
                    exec_summary.get("ranked_finding_refs") or [],
                    finding_refs,
                )
            findings = []
            for finding_ref in finding_refs:
                finding = resolve_finding(catalog, finding_ref)
                if not finding:
                    continue
                findings.append({
                    "headline": finding.get("headline"),
                    "clinical_reason": finding.get("clinical_reason"),
                    "recommendation": finding.get("recommendation"),
                    "priority": finding.get("priority"),
                    "finding_id": finding.get("finding_id"),
                    "potential_consequence": finding.get("potential_consequence"),
                    "monitoring": finding.get("monitoring"),
                    "follow_up": finding.get("follow_up"),
                    "evidence": finding.get("evidence_sources") or [],
                    "therapeutic_alternatives": finding.get("therapeutic_alternatives") or finding.get("alternatives") or [],
                })
            medications.append({
                "medication": med.get("display_name") or med.get("medication"),
                "overall_severity": med.get("overall_severity"),
                "overall_priority": med.get("overall_priority"),
                "finding_refs": finding_refs,
                "findings": _sort_findings(findings, rank_index=rank_index or None),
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
        ranked_findings=pipeline_result.get("ranked_findings"),
        contraindication_report=pipeline_result.get("contraindication_report"),
        dose_adjustment_report=pipeline_result.get("dose_adjustment_report"),
        allergy_report=pipeline_result.get("allergy_report"),
        interaction_report=pipeline_result.get("interaction_report"),
        optimization_report=pipeline_result.get("optimization_report"),
        pill_burden_report=pipeline_result.get("pill_burden_report"),
        medications=pipeline_result.get("medications"),
        duplicate_therapy_report=pipeline_result.get("duplicate_therapy_report"),
        guideline_report=pipeline_result.get("guideline_report"),
        lab_assessment=pipeline_result.get("lab_assessment"),
        lactation_report=pipeline_result.get("lactation_report"),
        pregnancy_report=pipeline_result.get("pregnancy_report") or pipeline_result.get("pregnancy_dose_report"),
        deprescribing_report=pipeline_result.get("deprescribing_report"),
    )
    patient_context = build_patient_context(
        pipeline_result.get("patient"),
        pipeline_result.get("lab_assessment"),
    )

    return {
        "title": med_meta["title"],
        "executive_summary": executive_summary,
        "patient_context": patient_context,
        "guideline_report": pipeline_result.get("guideline_report"),
        "findings_catalog": pipeline_result.get("findings_catalog") or {},
        "overall_severity": med_meta["overall_severity"],
        "medication_count": med_meta["medication_count"],
        "finding_count": med_meta["finding_count"],
        "medications": medications,
        "lactation_report": pipeline_result.get("lactation_report"),
        "pregnancy_report": pipeline_result.get("pregnancy_report") or pipeline_result.get("pregnancy_dose_report"),
        "deprescribing_report": pipeline_result.get("deprescribing_report"),
        "lactation_safety_count": pipeline_result.get("lactation_safety_count", 0),
        "pregnancy_safety_count": pipeline_result.get("pregnancy_safety_count", 0),
        "deprescribing_finding_count": pipeline_result.get("deprescribing_finding_count", 0),
        "guideline_optimizer_finding_count": pipeline_result.get("guideline_optimizer_finding_count", 0),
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

    key_findings = exec_summary.get("key_findings") or []
    ranked_lines = exec_summary.get("ranked_priority_lines") or []
    if ranked_lines:
        lines.append("Priority Findings")
        for item in ranked_lines:
            lines.append(f"  • {item}")
        lines.append("")
    elif key_findings:
        lines.append("Key Findings")
        for item in key_findings:
            lines.append(f"  • {item}")
        lines.append("")

    if ranked_lines and key_findings:
        lines.append("Additional Context")
        for item in key_findings:
            lines.append(f"  • {item}")
        lines.append("")

    guideline_recs = (summary.get("guideline_report") or {}).get("guideline_recommendations") or {}
    if not guideline_recs and exec_summary.get("guideline_recommendations"):
        guideline_recs = exec_summary.get("guideline_recommendations") or {}
    rec_items = guideline_recs.get("recommendations") or []
    if rec_items:
        lines.append("Guideline Recommendations")
        for item in rec_items[:4]:
            society = (item.get("guideline") or {}).get("society") or "Guideline"
            topic = item.get("topic") or item.get("condition") or "Recommendation"
            lines.append(f"  • {society} — {topic}")
            recommendation = item.get("recommendation")
            if recommendation:
                lines.append(f"    {format_recommendation(recommendation)}")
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
    if guideline.get("status") == "no_findings":
        lines.append("Guideline Optimization: No medication-list gaps identified")
        lines.append("")
    elif guideline.get("status") == "not_enabled":
        lines.append("Guideline Optimization: Not enabled in this build")
        lines.append("")
    elif guideline.get("finding_count"):
        lines.append(
            f"Guideline Optimization Findings: {guideline.get('finding_count', 0)}",
        )
        lines.append("")

    counts = exec_summary.get("issue_counts") or {}
    if counts:
        lines.append(f"Major Drug Interactions: {counts.get('interactions', 0)}")
        lines.append(f"Contraindications: {counts.get('contraindications', 0)}")
        lines.append(f"Allergy Conflicts: {counts.get('allergy_conflicts', 0)}")
        lines.append(f"Allergy Cautions: {counts.get('allergy_cautions', 0)}")
        lines.append(f"Dose Adjustments: {counts.get('dose_adjustments', 0)}")
        lines.append(f"Lactation Safety Findings: {counts.get('lactation_safety', 0)}")
        lines.append(f"Pregnancy Safety Findings: {counts.get('pregnancy_safety', 0)}")
        lines.append(f"Hepatic Dose Adjustments: {counts.get('hepatic_dose', 0)}")
        lines.append(f"Deprescribing Findings: {counts.get('deprescribing', 0)}")
        lines.append(f"Guideline Optimization Findings: {counts.get('guideline_optimization', 0)}")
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


def _format_reproductive_safety_block(summary: dict) -> list[str]:
    lactation_report = summary.get("lactation_report") or {}
    pregnancy_report = summary.get("pregnancy_report") or {}
    lactation_findings = lactation_report.get("findings") or []
    pregnancy_findings = pregnancy_report.get("findings") or []

    if not lactation_findings and not pregnancy_findings:
        return []

    lines = [
        "Pregnancy & Lactation Safety",
        "===========================",
        "",
    ]

    if lactation_findings:
        lines.append(
            f"Lactation findings ({lactation_report.get('lactation_safety_count', len(lactation_findings))})",
        )
        for finding in lactation_findings:
            severity = PRIORITY_LABELS.get(finding.get("severity") or "moderate", "MODERATE")
            med = finding.get("raw_name") or finding.get("medication") or "Medication"
            lines.append(f"  [{severity}] {med}")
            if finding.get("source"):
                lines.append(f"    Source: {finding['source']}")
            excerpt = finding.get("recommendation_excerpt") or finding.get("recommendation")
            if excerpt:
                lines.append(f"    {format_recommendation(excerpt)}")
            for alt in finding.get("therapeutic_alternatives") or []:
                lines.append(f"    Alternative: {alt.get('suggestion')}")
            if finding.get("reference_url"):
                lines.append(f"    Reference: {finding['reference_url']}")
            lines.append("")

    if pregnancy_findings:
        trimester = pregnancy_report.get("pregnancy_trimester")
        header = f"Pregnancy findings ({pregnancy_report.get('pregnancy_safety_count', len(pregnancy_findings))})"
        if trimester:
            header += f" — trimester {trimester}"
        lines.append(header)
        for finding in pregnancy_findings:
            severity = PRIORITY_LABELS.get(finding.get("severity") or "moderate", "MODERATE")
            med = finding.get("raw_name") or finding.get("medication") or "Medication"
            lines.append(f"  [{severity}] {med}")
            if finding.get("source"):
                lines.append(f"    Source: {finding['source']}")
            excerpt = finding.get("recommendation_excerpt") or finding.get("recommendation")
            if excerpt:
                lines.append(f"    {format_recommendation(excerpt)}")
            for suggestion in finding.get("dose_suggestions") or []:
                label = suggestion.get("label") or suggestion.get("action") or "Dose suggestion"
                dose = suggestion.get("suggested_dose")
                if dose:
                    lines.append(f"    {label}: {dose}")
                else:
                    lines.append(f"    {label}")
            for alt in finding.get("therapeutic_alternatives") or []:
                lines.append(f"    Alternative: {alt.get('suggestion')}")
            if finding.get("reference_url"):
                lines.append(f"    Reference: {finding['reference_url']}")
            lines.append("")

    return lines


def _format_hepatic_dose_block(summary: dict, pipeline_result: dict | None = None) -> list[str]:
    dose_report = (pipeline_result or {}).get("dose_adjustment_report") or {}
    hepatic = dose_report.get("hepatic") or {}
    adjustments = hepatic.get("adjustments") or []
    if not adjustments:
        return []

    lines = [
        "Hepatic Dose Adjustments (Child-Pugh)",
        "=====================================",
        "",
    ]
    child_pugh = hepatic.get("child_pugh") or {}
    if child_pugh.get("class"):
        lines.append(
            f"Child-Pugh score {child_pugh.get('score')} — class {child_pugh.get('class')}",
        )
        lines.append("")

    for adjustment in adjustments:
        severity = PRIORITY_LABELS.get(adjustment.get("severity") or "moderate", "MODERATE")
        med = adjustment.get("raw_name") or adjustment.get("medication") or "Medication"
        lines.append(f"  [{severity}] {med}")
        if adjustment.get("child_pugh_class"):
            lines.append(f"    Child-Pugh class: {adjustment['child_pugh_class']}")
        excerpt = (
            adjustment.get("recommendation_excerpt")
            or adjustment.get("how_to_adjust")
            or adjustment.get("recommendation")
        )
        if excerpt:
            lines.append(f"    {format_recommendation(excerpt)}")
        lines.append("")

    note = hepatic.get("note")
    if note:
        lines.append(note)
        lines.append("")

    return lines


def _format_deprescribing_block(summary: dict) -> list[str]:
    deprescribing_report = summary.get("deprescribing_report") or {}
    findings = deprescribing_report.get("findings") or []
    if not findings:
        return []

    lines = [
        "Deprescribing & Potentially Inappropriate Medications",
        "====================================================",
        "",
    ]
    count = deprescribing_report.get(
        "deprescribing_finding_count",
        summary.get("deprescribing_finding_count", len(findings)),
    )
    lines.append(f"Findings ({count})")
    lines.append("")

    for finding in findings:
        severity = PRIORITY_LABELS.get(finding.get("severity") or "moderate", "MODERATE")
        headline = finding.get("rule_id") or finding.get("action") or "Deprescribing review"
        lines.append(f"  [{severity}] {headline}")
        if finding.get("source"):
            lines.append(f"    Source: {finding['source']}")
        if finding.get("matched_medications"):
            lines.append(f"    Medications: {', '.join(finding['matched_medications'][:5])}")
        excerpt = finding.get("recommendation_excerpt") or finding.get("recommendation")
        if excerpt:
            lines.append(f"    {format_recommendation(excerpt)}")
        if finding.get("reference_url"):
            lines.append(f"    Reference: {finding['reference_url']}")
        lines.append("")

    note = deprescribing_report.get("coverage_note")
    if note:
        lines.append(note)
        lines.append("")

    return lines


def _format_guideline_optimization_block(summary: dict) -> list[str]:
    guideline_report = summary.get("guideline_report") or {}
    findings = [
        item for item in (guideline_report.get("findings") or [])
        if item.get("rule_type") != "deprescribing"
    ]
    if not findings:
        return []

    lines = [
        "Guideline Optimization Findings",
        "===============================",
        "",
    ]
    for finding in findings:
        severity = PRIORITY_LABELS.get(finding.get("severity") or "moderate", "MODERATE")
        headline = finding.get("guideline") or finding.get("rule_id") or "Guideline finding"
        lines.append(f"  [{severity}] {headline}")
        if finding.get("source"):
            lines.append(f"    Source: {finding['source']}")
        if finding.get("matched_medications"):
            lines.append(f"    Medications: {', '.join(finding['matched_medications'][:5])}")
        if finding.get("reason_excerpt") or finding.get("reason"):
            lines.append(f"    Why: {finding.get('reason_excerpt') or finding.get('reason')}")
        for rec_line in _format_recommendation_block(
            finding.get("recommendation_excerpt") or finding.get("recommendation"),
        ):
            lines.append(f"    Recommendation: {rec_line}")
        for alt in finding.get("therapeutic_alternatives") or []:
            lines.append(f"    Alternative: {alt.get('suggestion')}")
            if alt.get("caution"):
                lines.append(f"      Note: {alt['caution']}")
        if finding.get("reference_url"):
            lines.append(f"    Reference: {finding['reference_url']}")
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
    if patient_context.get("breastfeeding") is True:
        lines.append("Breastfeeding: Yes")
    elif patient_context.get("breastfeeding") is False:
        lines.append("Breastfeeding: No")
    if patient_context.get("pregnancy_trimester"):
        lines.append(f"Pregnancy trimester: {patient_context['pregnancy_trimester']}")
    if patient_context.get("conditions"):
        lines.append(f"Key conditions: {', '.join(patient_context['conditions'])}")
    if patient_context.get("labs"):
        lines.append(f"Key labs: {', '.join(patient_context['labs'])}")
    missing_labs = patient_context.get("missing_labs") or []
    if missing_labs:
        lines.append(f"Missing labs for regimen review: {', '.join(missing_labs)}")
    if lines:
        lines.append("")

    lines.extend(_format_executive_summary_block(summary))
    ranked_refs = (summary.get("executive_summary") or {}).get("ranked_finding_refs") or []
    catalog = summary.get("findings_catalog") or {}
    if ranked_refs:
        lines.extend(format_ranked_detailed_sections(catalog, ranked_refs))
    else:
        lines.extend(_format_reproductive_safety_block(summary))
        lines.extend(_format_hepatic_dose_block(summary, pipeline_result))
        lines.extend(_format_deprescribing_block(summary))
        lines.extend(_format_guideline_optimization_block(summary))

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
            if finding.get("potential_consequence") and finding.get("potential_consequence") != finding.get("clinical_reason"):
                lines.append(f"  If ignored: {finding['potential_consequence']}")
            if finding.get("monitoring"):
                lines.append(f"  Monitor: {finding['monitoring']}")
            if finding.get("follow_up"):
                lines.append(f"  Follow-up: {finding['follow_up']}")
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
