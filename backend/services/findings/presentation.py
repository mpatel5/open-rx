"""Ranked finding presentation for executive summary and report sections."""

from __future__ import annotations

from collections import defaultdict

from backend.models.finding import Finding

CATEGORY_ISSUE_KEYS = {
    "interaction": "interactions",
    "contraindication": "contraindications",
    "pregnancy": "pregnancy_safety",
    "allergy": "allergy_conflicts",
    "allergy_caution": "allergy_cautions",
    "renal_dose": "dose_adjustments",
    "pregnancy_dose": "dose_adjustments",
    "hepatic_dose": "hepatic_dose",
    "lactation": "lactation_safety",
    "deprescribing": "deprescribing",
    "geriatric_safety": "geriatric_safety",
    "guideline_gap": "guideline_optimization",
    "guideline_optimization": "guideline_optimization",
}

DETAIL_SECTIONS: tuple[tuple[str, frozenset[str], str], ...] = (
    (
        "pregnancy_lactation",
        frozenset({"pregnancy", "lactation"}),
        "Pregnancy & Lactation Safety",
    ),
    (
        "hepatic_dose",
        frozenset({"hepatic_dose"}),
        "Hepatic Dose Adjustments (Child-Pugh)",
    ),
    (
        "deprescribing",
        frozenset({"deprescribing"}),
        "Deprescribing & Potentially Inappropriate Medications",
    ),
    (
        "geriatric_safety",
        frozenset({"geriatric_safety"}),
        "Geriatric Safety",
    ),
    (
        "guideline_optimization",
        frozenset({"guideline_gap", "guideline_optimization"}),
        "Guideline Optimization Findings",
    ),
    (
        "medication_safety",
        frozenset({"contraindication", "allergy", "interaction", "renal_dose"}),
        "Clinical Safety Findings",
    ),
)


def ranked_finding_refs(ranked_findings: list[Finding]) -> list[str]:
    return [finding.resolved_finding_id() for finding in ranked_findings]


def immediate_action_refs(ranked_findings: list[Finding]) -> list[str]:
    refs: list[str] = []
    for finding in ranked_findings:
        if finding.priority() in {"high", "moderate"}:
            refs.append(finding.resolved_finding_id())
            continue
        if finding.severity in {"high", "major", "critical"}:
            refs.append(finding.resolved_finding_id())
    return refs


def severity_tier(finding: Finding) -> str:
    if finding.severity in {"critical", "major"}:
        return "CRITICAL"
    if finding.category in {"contraindication", "pregnancy", "allergy"} and finding.severity == "high":
        return "CRITICAL"
    if finding.severity == "high" or finding.priority() == "high":
        return "HIGH"
    if finding.severity == "moderate" or finding.priority() == "moderate":
        return "MEDIUM"
    if finding.severity == "low" and finding.category in {"guideline_gap", "guideline_optimization"}:
        return "INFORMATIONAL"
    return "LOW"


def _issue_count_key(finding: Finding) -> str | None:
    if finding.category == "allergy":
        if finding.extra.get("allergy_caution") or finding.legacy_finding_type_value() == "allergy_caution":
            return "allergy_cautions"
        return "allergy_conflicts"
    return CATEGORY_ISSUE_KEYS.get(finding.category)


def issue_counts_from_findings(ranked_findings: list[Finding]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for finding in ranked_findings:
        key = _issue_count_key(finding)
        if key:
            counts[key] += 1
    return dict(counts)


def ranked_priority_lines(
    ranked_findings: list[Finding],
    findings_catalog: dict[str, dict],
    *,
    limit: int = 10,
) -> list[str]:
    from backend.services.reports.executive_summary import format_immediate_action

    lines: list[str] = []
    action_refs = set(immediate_action_refs(ranked_findings))
    for finding in ranked_findings:
        finding_id = finding.resolved_finding_id()
        if finding_id not in action_refs:
            continue
        entry = findings_catalog.get(finding_id) or finding.to_catalog_entry()
        display = entry.get("display_name") or entry.get("medication") or finding_id
        action = format_immediate_action(display, entry)
        lines.append(f"{severity_tier(finding)} — {action}")
        if len(lines) >= limit:
            break
    return lines


def group_ranked_refs_by_section(
    ranked_findings: list[Finding],
) -> dict[str, list[str]]:
    section_refs: dict[str, list[str]] = {section_id: [] for section_id, _, _ in DETAIL_SECTIONS}
    assigned: set[str] = set()

    for finding in ranked_findings:
        finding_id = finding.resolved_finding_id()
        if finding_id in assigned:
            continue
        for section_id, categories, _ in DETAIL_SECTIONS:
            if finding.category in categories:
                section_refs[section_id].append(finding_id)
                assigned.add(finding_id)
                break

    return {key: value for key, value in section_refs.items() if value}


def _section_for_finding(entry: dict) -> str | None:
    category = entry.get("category") or entry.get("finding_type") or ""
    for section_id, categories, _ in DETAIL_SECTIONS:
        if category in categories:
            return section_id
    legacy_type = entry.get("finding_type") or ""
    legacy_map = {
        "pregnancy_safety": "pregnancy_lactation",
        "lactation_safety": "pregnancy_lactation",
        "hepatic_dose": "hepatic_dose",
        "deprescribing": "deprescribing",
        "geriatric_safety": "geriatric_safety",
        "guideline_gap": "guideline_optimization",
        "guideline_optimization": "guideline_optimization",
        "renal_impairment": "medication_safety",
        "renal_dose_adjustment": "medication_safety",
        "allergy_conflict": "medication_safety",
        "allergy_caution": "medication_safety",
    }
    return legacy_map.get(legacy_type)


def group_catalog_refs_by_section(
    ranked_finding_refs: list[str],
    findings_catalog: dict[str, dict],
) -> dict[str, list[str]]:
    section_refs: dict[str, list[str]] = {section_id: [] for section_id, _, _ in DETAIL_SECTIONS}
    for finding_id in ranked_finding_refs:
        entry = findings_catalog.get(finding_id) or {}
        section_id = _section_for_finding(entry)
        if section_id:
            section_refs[section_id].append(finding_id)
    return {key: value for key, value in section_refs.items() if value}


def sort_catalog_refs_by_rank(
    ranked_finding_refs: list[str],
    refs: list[str],
) -> list[str]:
    rank_index = {finding_id: index for index, finding_id in enumerate(ranked_finding_refs)}
    return sorted(refs, key=lambda finding_id: rank_index.get(finding_id, len(rank_index)))


def _priority_label(entry: dict) -> str:
    priority = entry.get("priority") or entry.get("severity") or "low"
    labels = {"high": "HIGH", "moderate": "MODERATE", "low": "LOW"}
    return labels.get(priority, str(priority).upper())


def format_ranked_detailed_sections(
    findings_catalog: dict[str, dict],
    ranked_finding_refs: list[str],
) -> list[str]:
    from backend.services.reports.clinical_text import format_recommendation

    grouped = group_catalog_refs_by_section(ranked_finding_refs, findings_catalog)
    lines: list[str] = []

    for section_id, _, title in DETAIL_SECTIONS:
        refs = sort_catalog_refs_by_rank(ranked_finding_refs, grouped.get(section_id) or [])
        if not refs:
            continue

        lines.extend([
            title,
            "=" * len(title),
            "",
        ])
        for finding_id in refs:
            finding = findings_catalog.get(finding_id) or {}
            severity = _priority_label(finding)
            med = finding.get("display_name") or finding.get("medication") or finding_id
            headline = finding.get("headline") or finding.get("finding_type") or "Finding"
            lines.append(f"  [{severity}] {med} — {headline}")
            reason = finding.get("clinical_reason") or finding.get("reason")
            if reason:
                lines.append(f"    Why: {reason}")
            consequence = finding.get("potential_consequence")
            if consequence and consequence != reason:
                lines.append(f"    If ignored: {consequence}")
            monitoring = finding.get("monitoring")
            if monitoring:
                lines.append(f"    Monitor: {monitoring}")
            follow_up = finding.get("follow_up")
            if follow_up:
                lines.append(f"    Follow-up: {follow_up}")
            recommendation = finding.get("recommendation")
            if recommendation:
                lines.append(f"    {format_recommendation(recommendation)}")
            for alt in finding.get("therapeutic_alternatives") or []:
                lines.append(f"    Alternative: {alt.get('suggestion')}")
            reference_url = finding.get("reference_url")
            if reference_url:
                lines.append(f"    Reference: {reference_url}")
            lines.append("")

    return lines
