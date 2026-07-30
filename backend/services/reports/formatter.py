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
from backend.services.reports.clinical_definitions import format_clinical_definitions_block
from backend.services.reports.mos_appendix import format_mos_appendix_text
from backend.services.reports.clinical_text import format_recommendation
from backend.services.reports.executive_summary import build_executive_summary, format_immediate_action
from backend.services.reports.finding_catalog import resolve_finding
from backend.services.optimization.optimized_regimen import format_recommended_regimen_text
from backend.services.reports.optimization_impact_dashboard import format_optimization_impact_dashboard
from backend.services.reports.optimization_pathways import format_optimization_pathways_text
from backend.services.reports.validation_benchmark import format_validation_benchmark_text
from backend.services.reports.cost_optimization import (
    format_cost_savings_table,
    format_medication_prices_lines,
)
from backend.services.reports.action_dashboard import format_action_dashboard_text
from backend.services.reports.expected_clinical_outcomes import format_expected_clinical_outcomes_text
from backend.services.reports.presentation_engine import (
    format_action_dashboard_rec_centric,
    format_cost_optimization_grouped,
    format_medication_analysis,
    format_monitoring_from_registry,
    format_recommendation_registry_master,
    format_recommendation_tasks,
)
from backend.services.reports.mos_product import format_mos_hero
from backend.services.reports.report_layers import (
    DETAIL_LEVEL_LAYERS,
    LAYER_APPENDIX,
    LAYER_DETAILS,
    LAYER_EVIDENCE,
    LAYER_EXECUTIVE,
    LAYER_ACTION_ITEMS,
    LAYER_MEDICATION_REVIEW,
    REPORT_LAYERS,
    format_layer_banner,
    layers_for_detail_level,
)
from backend.services.reports.interaction_registry import format_interaction_catalog_text
from backend.services.reports.evidence_provenance import (
    format_evidence_concise,
    format_evidence_provenance,
    format_recommendation_confidence_lines,
)
from backend.services.reports.shared_decision_making import format_shared_decision_making_text
from backend.services.reports.monitoring_care_plan import format_monitoring_care_plan_text
from backend.services.reports.patient_report import format_patient_report_text
from backend.services.reports.preventive_care import format_preventive_care_text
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

    from backend.services.data_availability import (
        breastfeeding_status,
        pregnancy_status,
    )

    return {
        "patient_line": _format_patient_line(patient),
        "pregnant": patient.get("pregnant"),
        "breastfeeding": patient.get("breastfeeding"),
        "pregnancy_status": pregnancy_status(patient),
        "breastfeeding_status": breastfeeding_status(patient),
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
        medication_optimization_plan=pipeline_result.get("medication_optimization_plan"),
        patient=pipeline_result.get("patient"),
    )
    patient_context = build_patient_context(
        pipeline_result.get("patient"),
        pipeline_result.get("lab_assessment"),
    )

    medication_optimization_plan = pipeline_result.get("medication_optimization_plan")
    if not medication_optimization_plan:
        from backend.services.reports.medication_plan import build_medication_optimization_plan

        med_report = build_medication_safety_report(
            pipeline_result.get("contraindication_report"),
            pipeline_result.get("dose_adjustment_report"),
            pipeline_result.get("allergy_report"),
            pipeline_result.get("interaction_report"),
            medications=pipeline_result.get("medications"),
            patient=pipeline_result.get("patient"),
        )
        medication_optimization_plan = build_medication_optimization_plan(
            med_report,
            ranked_findings=pipeline_result.get("ranked_findings"),
            findings_catalog=pipeline_result.get("findings_catalog"),
            medications=pipeline_result.get("medications"),
            duplicate_therapy_report=pipeline_result.get("duplicate_therapy_report"),
            guideline_report=pipeline_result.get("guideline_report"),
            dose_adjustment_report=pipeline_result.get("dose_adjustment_report"),
            deprescribing_report=pipeline_result.get("deprescribing_report"),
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
        "deprescribing_detail_report": pipeline_result.get("deprescribing_detail_report"),
        "patient_report": pipeline_result.get("patient_report"),
        "medication_optimization_plan": medication_optimization_plan,
        "lactation_safety_count": pipeline_result.get("lactation_safety_count", 0),
        "pregnancy_safety_count": pipeline_result.get("pregnancy_safety_count", 0),
        "deprescribing_finding_count": pipeline_result.get("deprescribing_finding_count", 0),
        "guideline_optimizer_finding_count": pipeline_result.get("guideline_optimizer_finding_count", 0),
    }


def _format_executive_summary_block(
    summary: dict,
    *,
    include_priorities: bool = True,
    data_completeness: dict | None = None,
) -> list[str]:
    exec_summary = summary.get("executive_summary") or {}
    lines = [
        "Executive Summary",
        "=================",
        "",
    ]

    score_display = exec_summary.get("optimization_score_display")
    score_tiers = exec_summary.get("score_tiers") or []
    if score_display:
        title = exec_summary.get("optimization_score_title", "Medication Optimization Score")
        lines.append(f"{title}: {score_display}")
        score_category = exec_summary.get("score_category")
        if score_category:
            lines.append(score_category)
        if score_tiers:
            lines.append("Score tiers:")
            for tier in score_tiers:
                score = tier.get("score")
                if score is not None:
                    lines.append(f"  • {tier.get('label')}: {score:g}")
        breakdown = exec_summary.get("score_breakdown") or []
        if breakdown:
            lines.append("Score breakdown:")
            for item in breakdown:
                label = item.get("label") or item.get("component")
                penalty = item.get("penalty")
                contribution = item.get("contribution")
                if penalty is not None:
                    lines.append(f"  • {label}: −{penalty}")
                elif contribution is not None:
                    lines.append(f"  • {label}: {contribution:g}")
        lines.append("")

    narrative = exec_summary.get("clinical_narrative")
    if narrative:
        lines.append(narrative)
        lines.append("")

    overall_risk = exec_summary.get("overall_risk_label") or exec_summary.get("overall_risk")
    if overall_risk:
        completeness = data_completeness or {}
        provisional = bool(completeness.get("missing"))
        confidence = completeness.get("confidence_level")
        blocked = completeness.get("blocked_analyses") or []
        # When critical clinical data is missing, a reassuring risk label is unsafe —
        # we cannot claim "LOW RISK" while unable to evaluate the very things that
        # drive risk. Report the risk as indeterminate and say why. Confidence can
        # be "low" from sparse demographics alone, so key off the explicit flag.
        critical_missing = bool(completeness.get("critical_labs_missing"))
        if critical_missing:
            lines.append("Clinical Risk: Unable to fully determine")
            reason_bits = "critical laboratory information is unavailable"
            if blocked:
                reason_bits += f" ({', '.join(str(b).lower() for b in blocked[:4])} not assessed)"
            lines.append(f"Reason: {reason_bits[0].upper()}{reason_bits[1:]}")
            lines.append("Assessment Confidence: Low")
            lines.append(f"Estimated risk on available data: {overall_risk}")
        elif provisional:
            lines.append(f"Clinical Risk (provisional): {overall_risk}")
            if confidence:
                lines.append(f"Assessment Confidence: {str(confidence).title()}")
            lines.append(
                "Overall Assessment: Incomplete — risk cannot be fully determined until "
                "missing data is obtained"
            )
        else:
            lines.append(f"Overall Risk: {overall_risk}")
        lines.append("")

    top_priorities = exec_summary.get("top_priorities") or []
    if include_priorities and top_priorities:
        lines.append("Top Priorities")
        for action in top_priorities:
            tier = action.get("tier") or "MEDIUM"
            med = action.get("medication") or "Regimen"
            text = action.get("action") or "Review"
            lines.append(f"  {action.get('priority', '?')}. [{tier}] {med}: {text}")
        lines.append("")

    counts = exec_summary.get("issue_counts") or {}
    if counts:
        summary_bits = []
        if counts.get("interactions"):
            summary_bits.append(f"{counts['interactions']} interactions")
        if counts.get("contraindications"):
            summary_bits.append(f"{counts['contraindications']} contraindications")
        if counts.get("dose_adjustments"):
            summary_bits.append(f"{counts['dose_adjustments']} renal dose issues")
        if counts.get("hepatic_dose"):
            summary_bits.append(f"{counts['hepatic_dose']} hepatic dose issues")
        if counts.get("deprescribing"):
            summary_bits.append(f"{counts['deprescribing']} deprescribing")
        if counts.get("guideline_optimization"):
            summary_bits.append(f"{counts['guideline_optimization']} guideline gaps")
        if summary_bits:
            lines.append("Summary: " + ", ".join(summary_bits))
            lines.append("")

    pill_burden = exec_summary.get("pill_burden") or {}
    if pill_burden.get("display"):
        lines.append(f"Estimated Pill Burden: {pill_burden['display']}")
        schedule = pill_burden.get("schedule_display")
        if schedule:
            lines.append(f"  By time of day: {schedule}")
        suggestions = pill_burden.get("simplification_suggestions") or []
        if suggestions:
            lines.append("  Simplification opportunities:")
            for suggestion in suggestions[:3]:
                lines.append(f"    • {suggestion}")
        lines.append("")

    return lines


def _format_top_priorities_block(exec_summary: dict) -> list[str]:
    top_priorities = exec_summary.get("top_priorities") or []
    if not top_priorities:
        return []
    lines = [
        "Top Five Actions",
        "================",
        "",
    ]
    for action in top_priorities[:5]:
        tier = action.get("tier") or "MEDIUM"
        med = action.get("medication") or "Regimen"
        text = action.get("action") or "Review"
        lines.append(f"  {action.get('priority', '?')}. [{tier}] {med}: {text}")
    lines.append("")
    return lines


def _format_optimization_score_block(dashboard: dict, optimization_report: dict | None = None) -> list[str]:
    scores = (dashboard or {}).get("scores") or {}
    opt = optimization_report or {}
    methodology = opt.get("publishable_methodology") or {}
    breakdown = opt.get("score_breakdown") or []
    if not scores and not breakdown and not methodology:
        return []

    lines = [
        opt.get("score_title") or "OpenRx Optimization Score",
        "=" * len(opt.get("score_title") or "OpenRx Optimization Score"),
        "",
    ]

    overall = scores.get("overall") or {}
    if overall.get("current") is not None and overall.get("projected") is not None:
        lines.append(f"Overall: {overall['current']:g} → {overall['projected']:g}")
        lines.append("")

    components = methodology.get("components") or []
    if components:
        lines.append("Score breakdown (earned / max)")
        for row in components:
            earned = row.get("earned")
            max_points = row.get("max_points")
            label = row.get("label") or "Component"
            weight = row.get("weight_pct")
            if earned is not None and max_points is not None:
                suffix = f" ({weight}% weight)" if weight is not None else ""
                lines.append(f"  {label}{suffix}: {earned:g}/{max_points:g}")
        target = methodology.get("target_model") or []
        if target:
            lines.append("  Target model (planned): " + ", ".join(
                f"{row['label']} {row['weight_pct']}%"
                for row in target
            ))
        for equation in methodology.get("equations") or []:
            lines.append(f"  {equation}")
        taxonomy = methodology.get("safety_penalty_taxonomy") or []
        if taxonomy:
            lines.append("  Safety penalty taxonomy:")
            for item in taxonomy:
                lines.append(f"    • {item.get('label')}: {item.get('description')}")
        applied = methodology.get("safety_penalties_applied") or []
        if applied:
            lines.append("  Penalties applied this case:")
            for item in applied:
                lines.append(f"    • {item.get('label')}: −{item.get('penalty')}")
        note = methodology.get("note") or opt.get("weight_model_note")
        if note:
            lines.append(f"  Note: {note}")
        lines.append("")
    elif opt.get("weights"):
        lines.append("Scoring methodology (active weights)")
        weight_rows = (
            ("safety", "Safety"),
            ("cost", "Cost"),
            ("pill_burden", "Pill burden"),
        )
        weights = opt.get("weights") or {}
        for key, label in weight_rows:
            weight = weights.get(key)
            block = scores.get(key) or {}
            if weight is not None and block.get("current") is not None:
                pct = int(round(float(weight) * 100))
                lines.append(f"  {label}: {pct}% weight (current subscore {block['current']:g})")
        lines.append("")

    for key, label in (
        ("safety", "Safety"),
        ("cost", "Cost"),
        ("pill_burden", "Pill burden"),
    ):
        block = scores.get(key) or {}
        if block.get("current") is not None and block.get("projected") is not None:
            lines.append(f"{label}: {block['current']:g} → {block['projected']:g}")
    lines.append("")
    return lines


def _format_guideline_section(summary: dict) -> list[str]:
    return _format_guideline_optimization_block(summary)


def _format_report_appendix(
    summary: dict,
    pipeline_result: dict | None = None,
) -> list[str]:
    """Simulator and supplemental detail at end of report."""
    lines: list[str] = []
    exec_summary = summary.get("executive_summary") or {}
    score_sims = (
        (pipeline_result or {}).get("score_simulations")
        or summary.get("score_simulations")
        or []
    )
    sim_block = _format_score_simulator_block(
        score_sims,
        exec_summary.get("optimization_score"),
        score_tiers=(
            exec_summary.get("score_tiers")
            or ((pipeline_result or {}).get("optimization_impact_dashboard") or {}).get("score_tiers")
        ),
    )
    if sim_block:
        lines.extend(sim_block)

    repro_lines = _format_reproductive_safety_block(summary)
    if repro_lines:
        if not lines:
            lines.append("")
        lines.extend(repro_lines)

    hepatic_lines = _format_hepatic_dose_block(summary, pipeline_result)
    if hepatic_lines and not any(
        "hepatic" in (item.get("display_name") or "").lower()
        for item in (summary.get("medication_optimization_plan") or {}).get("medications") or []
    ):
        if not lines:
            lines.append("")
        lines.extend(hepatic_lines)

    pathways_lines = format_optimization_pathways_text(
        (pipeline_result or {}).get("optimization_pathways"),
    )
    if pathways_lines:
        if not lines:
            lines.append("")
        lines.extend(pathways_lines)

    validation_lines = format_validation_benchmark_text(
        (pipeline_result or {}).get("validation_benchmark"),
    )
    if validation_lines:
        if not lines:
            lines.append("")
        lines.extend(validation_lines)

    mos_lines = format_mos_appendix_text(
        (pipeline_result or {}).get("optimization_report")
        or summary.get("optimization_report"),
    )
    if mos_lines:
        if not lines:
            lines.append("")
        lines.extend(mos_lines)

    return lines


def _format_medication_cards(plan: dict) -> list[str]:
    medications = plan.get("medications") or []
    if not medications:
        return []

    title = plan.get("title", "Medication Analysis")
    if title == "Medication Optimization Plan":
        title = "Medication Analysis"
    lines = [
        title,
        "=" * len(title),
        "",
    ]

    for med in medications:
        display = med.get("display_name") or med.get("medication") or "Medication"
        lines.append(display)
        lines.append("-" * len(display))
        lines.append(f"Risk: {med.get('risk') or med.get('overall_tier') or 'LOW'}")
        lines.append("")

        hepatic_card = med.get("hepatic_card")
        if hepatic_card:
            lines.append("Hepatic dosing (Child-Pugh)")
            if hepatic_card.get("child_pugh_class"):
                lines.append(f"  Child-Pugh class: {hepatic_card['child_pugh_class']}")
            if hepatic_card.get("current_dose"):
                lines.append(f"  Current dose: {hepatic_card['current_dose']}")
            if hepatic_card.get("recommended"):
                lines.append(f"  Recommended: {hepatic_card['recommended']}")
            if hepatic_card.get("monitor"):
                lines.append(f"  Monitor: {hepatic_card['monitor']}")
            lines.append("")

        grouped = med.get("grouped_items") or {}
        if grouped:
            for group_name in ("Critical", "Moderate", "Minor"):
                group_items = grouped.get(group_name) or []
                if not group_items:
                    continue
                lines.append(group_name)
                for item in group_items:
                    lines.append(f"  • {item.get('problem') or item.get('label')}")
                lines.append("")

        detail_items = med.get("items") or []
        if detail_items:
            for item in detail_items[:6]:
                headline = item.get("problem") or item.get("label")
                lines.append(headline)
                if item.get("why_it_matters"):
                    lines.append(f"  Why it matters: {item['why_it_matters']}")
                if item.get("recommended_action"):
                    lines.append(f"  Recommended change: {item['recommended_action']}")
                concise = format_evidence_concise(
                    item.get("evidence") or [],
                    include_confidence=True,
                )
                if concise:
                    lines.append("  Evidence:")
                    for prov_line in concise:
                        lines.append(f"    {prov_line}")
                elif item.get("evidence_sources"):
                    lines.append(f"  Evidence: {', '.join(item['evidence_sources'])}")
                monitoring = item.get("monitoring") or item.get("follow_up")
                if monitoring:
                    lines.append(f"  Monitoring: {monitoring}")
                expected = item.get("expected_benefit") or item.get("expected_outcome")
                if expected:
                    lines.append(f"  Expected outcome: {expected}")
                lines.append("")

        evidence = med.get("evidence") or []
        if evidence and not detail_items:
            lines.append("Evidence")
            lines.append(f"  {', '.join(evidence)}")
            lines.append("")

    return lines


def _format_cost_optimization_block(cost_report: dict | None) -> list[str]:
    report = cost_report or {}
    opportunities = report.get("opportunities") or []
    if (
        not opportunities
        and report.get("estimated_monthly_regimen_cost") is None
        and not report.get("medication_prices")
    ):
        return []

    lines = [
        report.get("title", "Cost Optimization Findings"),
        "=" * len(report.get("title", "Cost Optimization Findings")),
        "",
    ]

    price_lines = format_medication_prices_lines(report.get("medication_prices"))
    if price_lines:
        lines.extend(price_lines)
        lines.append("")

    if report.get("estimated_monthly_regimen_cost") is not None:
        lines.append(f"Estimated monthly regimen cost (Cost Plus proxy): ${report['estimated_monthly_regimen_cost']:g}")
        priced = report.get("medications_priced")
        checked = report.get("medications_checked")
        if priced is not None and checked is not None:
            lines.append(f"  ({priced} of {checked} medications priced above)")
        lines.append("")

    savings_table = format_cost_savings_table(report)
    if savings_table:
        lines.extend(savings_table)

    lines.append("Clinical-value opportunities")
    lines.append("")
    for index, item in enumerate(opportunities, start=1):
        lines.append(f"{index}. {item.get('medication') or 'Regimen'} — {item.get('issue')}")
        if item.get("current"):
            lines.append(f"   Current: {item['current']}")
        if item.get("alternative"):
            lines.append(f"   Alternative: {item['alternative']}")
        if item.get("estimated_monthly_cost") is not None:
            lines.append(f"   Estimated cost: ${item['estimated_monthly_cost']:g}/month")
        if item.get("estimated_savings_note"):
            lines.append(f"   Savings note: {item['estimated_savings_note']}")
        if item.get("rationale"):
            lines.append(f"   Rationale: {item['rationale']}")
        lines.append("")

    note = report.get("coverage_note")
    if note:
        lines.append(note)
        lines.append("")
    return lines


def _format_score_simulator_block(
    simulations: list[dict],
    current_score: float | None,
    *,
    score_tiers: list[dict] | None = None,
) -> list[str]:
    if not simulations or current_score is None:
        return []
    lines = [
        "Medication Change Simulator",
        "===========================",
        "",
    ]
    if score_tiers:
        lines.append("Score reference (these tiers should not be confused):")
        for tier in score_tiers:
            score = tier.get("score")
            if score is not None:
                lines.append(f"  • {tier.get('label')}: {score:g}")
        lines.append("")
    else:
        lines.append(f"Current regimen score: {current_score:g}")
        lines.append("")

    current_cost = simulations[0].get("current_monthly_cost") if simulations else None
    if current_cost is not None:
        lines.append(f"Current estimated monthly medicine cost (Cost Plus proxy): ${current_cost:g}")
        lines.append("")

    recommended = next(
        (t.get("score") for t in (score_tiers or []) if t.get("key") == "recommended_regimen"),
        None,
    )
    if recommended is not None:
        lines.append(
            f"Note: Recommended regimen score ({recommended:g}) is a full re-analysis. "
            "Simulator steps below model cumulative incremental changes and may reach a "
            "higher projected achievable score."
        )
        lines.append("")

    lines.append("Cumulative scenarios (each step builds on the prior):")
    lines.append("")
    for sim in simulations:
        projected = sim.get("projected_score")
        delta = sim.get("score_delta")
        delta_text = f" (+{delta:g})" if delta is not None and delta > 0 else ""
        cost_bits = []
        if sim.get("projected_monthly_cost") is not None:
            cost_bits.append(f"~${sim['projected_monthly_cost']:g}/mo")
        if sim.get("projected_monthly_cost_savings"):
            cost_bits.append(f"save ~${sim['projected_monthly_cost_savings']:g}/mo")
        cost_text = f" [{', '.join(cost_bits)}]" if cost_bits else ""
        label = sim.get("label") or "Scenario"
        if "→ projected" in label:
            label = label.split("→ projected", 1)[0].strip()
        if projected is not None:
            lines.append(f"  • {label}: {projected:g}{delta_text}{cost_text}")
    lines.append("")
    return lines


def _format_clinical_appendix(summary: dict, pipeline_result: dict | None = None) -> list[str]:
    """Brief supplemental sections not yet folded into medication cards."""
    lines: list[str] = []
    dep_lines = _format_deprescribing_block(summary)
    if dep_lines:
        lines.extend(dep_lines)
    guide_lines = _format_guideline_optimization_block(summary)
    if guide_lines:
        lines.extend(guide_lines)
    repro_lines = _format_reproductive_safety_block(summary)
    if repro_lines:
        lines.extend(repro_lines)
    hepatic_lines = _format_hepatic_dose_block(summary, pipeline_result)
    if hepatic_lines and not any(
        "hepatic" in (item.get("display_name") or "").lower()
        for item in (summary.get("medication_optimization_plan") or {}).get("medications") or []
    ):
        lines.extend(hepatic_lines)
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
    deprescribing_report = summary.get("deprescribing_detail_report") or summary.get("deprescribing_report") or {}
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
        deprescribing_report.get("finding_count", summary.get("deprescribing_finding_count", len(findings))),
    )
    lines.append(f"Findings ({count})")
    lines.append("")

    for finding in findings:
        severity = PRIORITY_LABELS.get(finding.get("severity") or "moderate", "MODERATE")
        meds = ", ".join(finding.get("matched_medications") or []) or "Medication review"
        lines.append(f"  [{severity}] {meds}")
        if finding.get("source"):
            lines.append(f"    Source: {finding['source']}")
        if finding.get("why_inappropriate"):
            lines.append(f"    Why inappropriate: {finding['why_inappropriate']}")
        if finding.get("expected_benefit"):
            lines.append(f"    Expected benefit: {finding['expected_benefit']}")
        if finding.get("suggested_taper"):
            lines.append(f"    Suggested taper: {finding['suggested_taper']}")
        if finding.get("monitoring"):
            lines.append(f"    Monitoring: {finding['monitoring']}")
        excerpt = finding.get("recommended_action") or finding.get("recommendation_excerpt") or finding.get("recommendation")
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


REPORT_SECTION_RULE = "=" * 80


def _format_report_section_header(title: str) -> list[str]:
    return [
        REPORT_SECTION_RULE,
        title.upper(),
        REPORT_SECTION_RULE,
        "",
    ]


_LAYER_BY_ID = {layer["id"]: layer for layer in REPORT_LAYERS}


def _layer_header(layer_id: str) -> list[str]:
    layer = _LAYER_BY_ID.get(layer_id)
    return format_layer_banner(layer) if layer else []


def _detail_level_footer(detail_level: str) -> list[str]:
    if detail_level == "full":
        return []
    shown = " → ".join(
        layer["title"]
        for layer in REPORT_LAYERS
        if layer["id"] in layers_for_detail_level(detail_level)
    )
    return [
        "",
        "─" * 60,
        f"{detail_level.title()} view: {shown}.",
        "Use --full for Evidence and Appendix. REC details: clinical_payload.recommendation_index.",
        "",
    ]


def format_prescriber_report(pipeline_result: dict, *, detail_level: str = "full") -> str:
    """Render the clinician/prescriber-facing medication optimization report."""
    if detail_level not in DETAIL_LEVEL_LAYERS:
        detail_level = "full"
    visible_layers = layers_for_detail_level(detail_level)

    summary = build_medication_safety_summary(pipeline_result)
    lines: list[str] = list(_format_report_section_header("Prescriber Report"))

    patient_context = summary.get("patient_context") or {}
    context_lines: list[str] = []
    if patient_context.get("patient_line"):
        context_lines.append(f"Patient: {patient_context['patient_line']}")
    preg_status = patient_context.get("pregnancy_status")
    if preg_status == "pregnant":
        context_lines.append("Pregnant: Yes")
    elif preg_status == "not_pregnant":
        context_lines.append("Pregnant: No")
    elif preg_status == "unknown":
        context_lines.append(
            "Pregnancy status: Unknown — pregnancy-specific guidance not performed; "
            "confirm before applying pregnancy-specific recommendations"
        )
    bf_status = patient_context.get("breastfeeding_status")
    if bf_status == "breastfeeding":
        context_lines.append("Breastfeeding: Yes")
    elif bf_status == "not_breastfeeding":
        context_lines.append("Breastfeeding: No")
    elif bf_status == "unknown":
        context_lines.append(
            "Breastfeeding status: Unknown — lactation-specific guidance not performed; "
            "confirm before applying lactation-specific recommendations"
        )
    if patient_context.get("pregnancy_trimester"):
        context_lines.append(f"Pregnancy trimester: {patient_context['pregnancy_trimester']}")
    if patient_context.get("conditions"):
        context_lines.append(f"Key conditions: {', '.join(patient_context['conditions'])}")
    if patient_context.get("labs"):
        context_lines.append(f"Key labs: {', '.join(patient_context['labs'])}")
    missing_labs = patient_context.get("missing_labs") or []
    if missing_labs:
        context_lines.append(f"Missing labs for regimen review: {', '.join(missing_labs)}")
    if context_lines:
        lines.extend(context_lines)
        lines.append("")

    registry = pipeline_result.get("recommendation_registry") or summary.get("recommendation_registry") or {}
    clinical_payload = pipeline_result.get("clinical_payload") or summary.get("clinical_payload") or {}
    plan = summary.get("medication_optimization_plan") or pipeline_result.get("medication_optimization_plan") or {}

    if LAYER_EXECUTIVE in visible_layers:
        from backend.services.reports.data_completeness_section import (
            format_data_completeness,
        )

        completeness = clinical_payload.get("data_completeness") or pipeline_result.get("data_completeness")
        lines.extend(_layer_header(LAYER_EXECUTIVE))
        lines.extend(_format_executive_summary_block(
            summary,
            include_priorities=False,
            data_completeness=completeness,
        ))
        mos_lines = format_mos_hero(clinical_payload.get("mos"))
        if mos_lines:
            lines.extend(mos_lines)
        completeness_lines = format_data_completeness(completeness)
        if completeness_lines:
            lines.extend(completeness_lines)
        from backend.services.reports.data_consistency_section import (
            format_data_consistency,
        )

        consistency = clinical_payload.get("data_consistency") or pipeline_result.get("data_consistency")
        consistency_lines = format_data_consistency(consistency)
        if consistency_lines:
            lines.extend(consistency_lines)

    if LAYER_MEDICATION_REVIEW in visible_layers:
        lines.extend(_layer_header(LAYER_MEDICATION_REVIEW))
        if plan.get("medications"):
            med_lines = format_medication_analysis(
                plan.get("medications"),
                registry,
                recommended_regimen=pipeline_result.get("recommended_regimen") or summary.get("recommended_regimen"),
            )
            if med_lines:
                lines.extend(med_lines)
            else:
                lines.extend(_format_medication_cards(plan))
        else:
            ranked_refs = (summary.get("executive_summary") or {}).get("ranked_finding_refs") or []
            catalog = summary.get("findings_catalog") or {}
            if ranked_refs:
                lines.extend(format_ranked_detailed_sections(catalog, ranked_refs))
            elif not summary.get("medications"):
                lines.append("No medication safety issues identified.")
                if detail_level == "summary":
                    lines.extend(_detail_level_footer(detail_level))
                    return "\n".join(lines).rstrip() + "\n"
                lines.append("")

    if LAYER_ACTION_ITEMS in visible_layers:
        lines.extend(_layer_header(LAYER_ACTION_ITEMS))
        lines.append(
            "Open work items reference canonical REC-### objects "
            "(clinical_payload.recommendation_index)."
        )
        lines.append("")
        dashboard_lines = format_action_dashboard_rec_centric(
            pipeline_result.get("action_dashboard") or summary.get("action_dashboard") or {},
        )
        if dashboard_lines:
            lines.extend(dashboard_lines)
            lines.append("")
        task_lines = format_recommendation_tasks(registry)
        if task_lines:
            lines.extend(task_lines)

    if LAYER_DETAILS in visible_layers:
        lines.extend(_layer_header(LAYER_DETAILS))
        priority_lines = format_recommendation_registry_master(registry)
        if priority_lines:
            lines.extend(priority_lines)

        dashboard = (
            pipeline_result.get("optimization_impact_dashboard")
            or summary.get("optimization_impact_dashboard")
            or {}
        )
        dashboard_lines = format_optimization_impact_dashboard(dashboard)
        if dashboard_lines:
            lines.extend(dashboard_lines)

        exec_summary = summary.get("executive_summary") or {}
        if not dashboard_lines:
            score_block = _format_optimization_score_block(
                dashboard,
                pipeline_result.get("optimization_report") or summary.get("optimization_report"),
            )
            if score_block:
                lines.extend(score_block)

        regimen_lines = format_recommended_regimen_text(
            pipeline_result.get("recommended_regimen") or {},
        )
        if regimen_lines:
            lines.extend(regimen_lines)

        sdm_lines = format_shared_decision_making_text(
            pipeline_result.get("shared_decision_making_report") or {},
        ).rstrip()
        if sdm_lines:
            lines.extend([sdm_lines, ""])

        if plan.get("medications"):
            monitoring = format_monitoring_from_registry(registry)
            if monitoring:
                lines.extend(monitoring)
                lines.append("")
            else:
                monitoring_legacy = format_monitoring_care_plan_text(
                    pipeline_result.get("monitoring_care_plan") or {},
                ).rstrip()
                if monitoring_legacy:
                    lines.extend([monitoring_legacy, ""])

            preventive = format_preventive_care_text(
                pipeline_result.get("preventive_care_report") or {},
            ).rstrip()
            if preventive:
                lines.extend([preventive, ""])

        cost_block = format_cost_optimization_grouped(
            pipeline_result.get("cost_optimization_report") or summary.get("cost_optimization_report"),
            registry=registry,
        )
        if cost_block:
            lines.extend(cost_block)

        dep_lines = _format_deprescribing_block(summary)
        if dep_lines:
            lines.extend(dep_lines)

        if not plan.get("medications"):
            lines.extend(_format_reproductive_safety_block(summary))
            lines.extend(_format_hepatic_dose_block(summary, pipeline_result))
            lines.extend(_format_guideline_optimization_block(summary))
            lines.extend([
                summary["title"],
                "=" * len(summary["title"]),
                "",
            ])
            for item in summary.get("medications") or []:
                lines.append(item["medication"])
                for finding in item["findings"]:
                    priority = PRIORITY_LABELS.get(finding.get("priority") or "low", "LOW")
                    lines.append(f"  [{priority}] {finding['headline']}")
                    if finding.get("clinical_reason"):
                        lines.append(f"  Why: {finding['clinical_reason']}")
                    for rec_line in _format_recommendation_block(finding.get("recommendation")):
                        lines.append(f"  Recommendation: {rec_line}")
                    lines.append("")
                lines.append("")

    if LAYER_EVIDENCE in visible_layers:
        lines.extend(_layer_header(LAYER_EVIDENCE))
        catalog = plan.get("interaction_catalog") or {}
        catalog_lines = format_interaction_catalog_text(catalog, recommendation_registry=registry)
        if catalog_lines:
            lines.extend(catalog_lines)
            lines.append("")

        outcomes = format_expected_clinical_outcomes_text(
            pipeline_result.get("expected_clinical_outcomes") or {},
        ).rstrip()
        if outcomes:
            lines.extend([outcomes, ""])

    if LAYER_APPENDIX in visible_layers:
        lines.extend(_layer_header(LAYER_APPENDIX))
        lines.extend(format_clinical_definitions_block())
        lines.extend(_format_report_appendix(summary, pipeline_result))

    lines.extend(_detail_level_footer(detail_level))
    return "\n".join(lines).rstrip() + "\n"


def format_patient_report_section(pipeline_result: dict) -> str:
    """Render the patient-facing plain-language report section."""
    patient_report = pipeline_result.get("patient_report")
    if not patient_report:
        return ""

    lines = list(_format_report_section_header("Patient Report"))
    lines.append(format_patient_report_text(patient_report).rstrip())
    return "\n".join(lines).rstrip() + "\n"


def format_medication_safety_summary(pipeline_result: dict, *, detail_level: str = "full") -> str:
    """Render prescriber and patient reports as separate labeled sections."""
    prescriber = format_prescriber_report(pipeline_result, detail_level=detail_level).rstrip()
    patient = format_patient_report_section(pipeline_result).rstrip()
    if patient:
        return f"{prescriber}\n\n{patient}\n"
    return prescriber + "\n"
