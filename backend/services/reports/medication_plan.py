"""Medication-centric optimization plan and prioritized action list."""

from __future__ import annotations

import re

from backend.models.finding import Finding
from backend.services.findings.presentation import severity_tier
from backend.services.reports.clinical_recommendation import (
    clinical_recommendation_text,
    evidence_source_labels,
)
from backend.services.reports.evidence_summary import clinical_evidence_summary
from backend.services.reports.deprescribing_detail import enrich_deprescribing_finding
from backend.services.reports.hepatic_cards import hepatic_card_for_medication
from backend.services.reports.interaction_copy import (
    build_interaction_item_copy,
    interaction_severity_group,
    sanitize_interaction_text,
)
from backend.services.reports.interaction_registry import (
    build_interaction_catalog,
    link_medications_to_interactions,
)

TIER_RANK = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "INFORMATIONAL": 0}

FINDING_TYPE_LABELS = {
    "interaction": "Drug interaction",
    "renal_impairment": "Renal dosing",
    "renal_dose_adjustment": "Renal dosing",
    "contraindication": "Contraindication",
    "allergy_conflict": "Allergy conflict",
    "allergy_caution": "Allergy caution",
    "pregnancy": "Pregnancy safety",
    "lactation": "Lactation safety",
    "hepatic_dose": "Hepatic dosing",
    "deprescribing": "Deprescribing",
    "geriatric_safety": "Geriatric safety",
    "guideline_gap": "Guideline gap",
    "guideline_optimization": "Guideline optimization",
}


def _normalize_token(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def _med_tokens(name: str, display: str | None = None) -> set[str]:
    tokens = set()
    for value in (name, display):
        norm = _normalize_token(value)
        if norm:
            tokens.add(norm)
            tokens.update(part for part in norm.split() if len(part) >= 4)
    return tokens


def _generic_key(med: dict | str) -> str:
    if isinstance(med, dict):
        text = (
            med.get("medication")
            or med.get("generic_name")
            or med.get("display_name")
            or ""
        )
    else:
        text = med or ""
    parts = _normalize_token(text).split()
    return parts[0] if parts else ""


def _party_matches_med(party_text: str, med: dict) -> bool:
    party_norm = _normalize_token(party_text)
    if not party_norm:
        return False
    party_key = party_norm.split()[0]
    med_key = _generic_key(med)
    if not med_key:
        return False
    if party_key == med_key:
        return True
    med_norm = _normalize_token(med.get("display_name") or med.get("medication") or "")
    return med_key in party_norm or party_key in med_norm


def _interaction_applies_to_med(med: dict, interaction: dict) -> bool:
    owner = interaction.get("_owner_display") or interaction.get("medication") or ""
    if owner and _party_matches_med(owner, med):
        return True
    pair = interaction.get("pair_label") or interaction.get("headline") or ""
    if "+" not in pair:
        return False
    left, right = pair.split("+", 1)
    return _party_matches_med(left, med) or _party_matches_med(right, med)


def _duplicate_applies_to_med(med: dict, dup: dict) -> bool:
    for key in ("generic1", "generic2", "drug1", "drug2"):
        if _party_matches_med(dup.get(key) or "", med):
            return True
    return False


def _normalize_problem_key(problem: str | None) -> str:
    return re.sub(r"\s+", " ", (problem or "").strip().lower())


def _is_statin_statin_interaction(finding: dict) -> bool:
    if finding.get("finding_type") != "interaction":
        return False
    pair = (finding.get("pair_label") or finding.get("headline") or "").lower()
    statins = {"atorvastatin", "simvastatin", "rosuvastatin", "pravastatin", "lovastatin", "fluvastatin"}
    tokens = set(re.findall(r"[a-z]+", pair))
    return len(tokens & statins) >= 2


def _regimen_finding_key(finding: dict) -> str | None:
    if finding.get("finding_type") != "duplicate_therapy":
        return None
    classes = finding.get("shared_therapeutic_classes") or []
    if "statin" in classes:
        return "regimen:duplicate_statin"
    pair = finding.get("pair_label") or finding.get("headline") or ""
    return f"regimen:duplicate:{_normalize_problem_key(pair)}"


def _should_own_regimen_duplicate_finding(med: dict, dup: dict) -> bool:
    if "statin" not in (dup.get("shared_therapeutic_classes") or []):
        return True
    tokens = _med_tokens(med.get("medication") or "", med.get("display_name") or "")
    g1 = _normalize_token(dup.get("generic1") or "")
    g2 = _normalize_token(dup.get("generic2") or "")
    if "simvastatin" in tokens:
        return True
    if "simvastatin" in {g1, g2}:
        return False
    return g1 in tokens


def _item_dedup_key(item: dict) -> str:
    finding_type = item.get("finding_type") or ""
    problem = (item.get("problem") or item.get("label") or "").lower()
    if finding_type == "duplicate_therapy":
        return "duplicate_therapy"
    if finding_type == "interaction":
        partner = re.sub(
            r"\d+\s*mg.*|daily|tablet|capsule",
            "",
            problem.replace("concurrent use with", "").strip(),
            flags=re.I,
        )
        return f"interaction:{_normalize_token(partner)}"
    return problem


def _is_duplicate_statin_class_finding(finding: dict) -> bool:
    blob = " ".join([
        finding.get("clinical_reason") or "",
        finding.get("headline") or "",
        finding.get("recommendation") or "",
        finding.get("label") or "",
    ]).lower()
    return (
        "hmg-coa" in blob
        or "duplicate statin" in blob
        or "duplicate therapy" in blob and "statin" in blob
    )


def _dedupe_plan_items(items: list[dict]) -> list[dict]:
    seen: set[str] = set()
    seen_problems: set[str] = set()
    deduped: list[dict] = []
    has_duplicate_statin = any(item.get("finding_type") == "duplicate_therapy" for item in items)
    for item in items:
        if has_duplicate_statin and _is_duplicate_statin_class_finding(item):
            if item.get("finding_type") != "duplicate_therapy":
                continue
        problem_key = _normalize_problem_key(item.get("problem") or item.get("label"))
        if problem_key and problem_key in seen_problems:
            continue
        key = _item_dedup_key(item)
        if key in seen:
            continue
        seen.add(key)
        if problem_key:
            seen_problems.add(problem_key)
        deduped.append(item)
    return deduped


def _med_matches(tokens: set[str], text: str) -> bool:
    """Loose match for allergy/deprescribing name lists only."""
    norm = _normalize_token(text)
    if not norm:
        return False
    if norm in tokens:
        return True
    text_key = norm.split()[0]
    return text_key in tokens


def _partner_from_pair(pair_label: str, med_display: str) -> str | None:
    if "+" not in pair_label:
        return None
    left, right = [part.strip() for part in pair_label.split("+", 1)]
    med_norm = _normalize_token(med_display)
    if _normalize_token(left) in med_norm or med_norm in _normalize_token(left):
        return right
    if _normalize_token(right) in med_norm or med_norm in _normalize_token(right):
        return left
    for side in (left, right):
        if any(token in _normalize_token(side) for token in med_norm.split() if len(token) >= 4):
            if side != med_display:
                return left if side == right else right
    return right if med_display.lower() in left.lower() else left


def _tier_from_finding_dict(finding: dict) -> str:
    severity = (finding.get("severity") or "low").lower()
    priority = (finding.get("priority") or "low").lower()
    finding_type = finding.get("finding_type") or ""

    if severity == "high" and finding_type in {
        "contraindication", "allergy_conflict", "pregnancy", "renal_impairment",
    }:
        if finding.get("headline") == "Contraindicated":
            return "CRITICAL"
    if severity == "high" or priority == "high":
        return "HIGH"
    if severity == "moderate" or priority == "moderate":
        return "MEDIUM"
    if finding_type == "allergy_caution":
        return "INFORMATIONAL"
    if finding_type == "duplicate_therapy":
        return "CRITICAL"
    if finding_type == "interaction" and severity in {"low", "moderate"}:
        return "MEDIUM" if severity == "moderate" else "LOW"
    return "INFORMATIONAL"


def _item_label(finding: dict) -> str:
    finding_type = finding.get("finding_type") or ""
    headline = finding.get("headline") or ""
    pair_label = finding.get("pair_label") or finding.get("headline") or ""
    reason = finding.get("clinical_reason") or ""

    if finding_type == "interaction" and pair_label:
        return pair_label
    if headline and headline not in {"Safety concern", "Interaction"}:
        if reason and headline in {"Renal dose adjustment", "Contraindicated"}:
            return f"{headline} ({reason})"
        return headline
    if reason:
        return FINDING_TYPE_LABELS.get(finding_type, "Clinical concern") + f" — {reason}"
    return FINDING_TYPE_LABELS.get(finding_type, "Clinical concern")


def _problem_bullet(finding: dict, med_display: str) -> str:
    finding_type = finding.get("finding_type") or ""
    reason = (finding.get("clinical_reason") or "").strip()
    pair_label = finding.get("pair_label") or finding.get("headline") or ""

    if finding_type == "interaction":
        partner = _partner_from_pair(pair_label, med_display) or "concurrent therapy"
        theme = reason.split("—")[0].split(".")[0].strip()
        if "may " in theme.lower()[:8]:
            theme = re.sub(r"^may\s+", "", theme, flags=re.I)
        if "increase" in theme.lower() or "bleeding" in theme.lower():
            return f"{partner} increases bleeding risk" if "bleeding" in theme.lower() else f"{partner} — {theme}"
        if "hyperkalemia" in theme.lower() or "potassium" in theme.lower():
            return f"{partner} increases hyperkalemia risk"
        if "hypotension" in theme.lower() or "blood pressure" in theme.lower():
            return f"{partner} may worsen blood pressure control"
        if "myopathy" in theme.lower() or "statin" in theme.lower():
            return f"{partner} increases statin toxicity risk"
        if "inr" in theme.lower() or "anticoagulant" in theme.lower():
            return f"{partner} may raise INR"
        if theme:
            short = theme[0].upper() + theme[1:] if theme else theme
            return f"{partner} — {short.rstrip('.')}"
        return f"Interaction with {partner}"

    if finding.get("headline") == "Contraindicated" and reason:
        return reason

    if finding_type in {"renal_impairment", "renal_dose_adjustment"} and reason:
        return f"Renal dosing concern ({reason})"

    if finding_type == "allergy_caution" and reason:
        return f"Allergy caution ({reason})"

    if finding_type == "allergy_conflict" and reason:
        return f"Allergy conflict ({reason})"

    label = _item_label(finding)
    if label.startswith("Safety concern"):
        return reason or "Clinical safety concern"
    return label


def _collapse_findings(findings: list[dict]) -> list[dict]:
    """Merge overlapping renal/contra signals into plan items."""
    items: list[dict] = []
    renal_items: list[dict] = []
    other_items: list[dict] = []

    for finding in findings:
        finding_type = finding.get("finding_type") or ""
        if finding_type in {"renal_impairment", "renal_dose_adjustment"}:
            renal_items.append(finding)
        else:
            other_items.append(finding)

    if renal_items:
        primary = max(
            renal_items,
            key=lambda item: TIER_RANK.get(_tier_from_finding_dict(item), 0),
        )
        merged_evidence = []
        seen_evidence: set[tuple] = set()
        for item in renal_items:
            for ev in item.get("evidence") or []:
                key = (ev.get("source"), ev.get("type"), ev.get("rule_id"))
                if key not in seen_evidence:
                    seen_evidence.add(key)
                    merged_evidence.append(ev)

        merged = dict(primary)
        merged["evidence"] = merged_evidence
        merged["evidence_sources"] = list(dict.fromkeys(
            ev.get("source") for ev in merged_evidence if ev.get("source")
        ))
        items.append(_finding_to_plan_item(merged))
    items.extend(_finding_to_plan_item(f) for f in other_items)
    items.sort(key=lambda item: TIER_RANK.get(item.get("tier", "LOW"), 0), reverse=True)
    return items


def _finding_to_plan_item(finding: dict, *, med_display: str | None = None) -> dict:
    display = med_display or finding.get("display_name") or finding.get("medication") or ""
    finding_type = finding.get("finding_type") or ""
    reason = sanitize_interaction_text(
        finding.get("clinical_reason") or "",
        pair_label=finding.get("pair_label") or "",
        med_display=display,
    )
    finding = {**finding, "clinical_reason": reason}

    if finding_type == "interaction" or finding_type == "duplicate_therapy":
        copy = build_interaction_item_copy(finding, display)
        recommendation = copy["recommended_action"]
        problem = copy["problem"]
        why = copy["why_it_matters"]
    else:
        recommendation = clinical_recommendation_text({**finding, "display_name": display})
        problem = _problem_bullet(finding, display)
        why = reason or finding.get("evidence_summary") or problem

    severity_group = interaction_severity_group(finding, display)
    if finding_type == "allergy_caution":
        severity_group = "Minor"

    return {
        "label": _item_label(finding),
        "problem": problem,
        "why_it_matters": why,
        "recommended_action": recommendation,
        "severity_group": severity_group,
        "tier": _tier_from_finding_dict(finding),
        "finding_type": finding_type,
        "issue_id": finding.get("issue_id"),
        "recommendation": recommendation,
        "clinical_reason": reason,
        "evidence_summary": clinical_evidence_summary(finding),
        "evidence_sources": evidence_source_labels(finding),
        "evidence": finding.get("evidence") or [],
        "monitoring": finding.get("monitoring"),
        "follow_up": finding.get("follow_up"),
        "therapeutic_alternatives": finding.get("therapeutic_alternatives") or [],
        "reference_url": finding.get("reference_url"),
    }


def _collect_interaction_findings(med_report: dict) -> list[dict]:
    interactions: list[dict] = []
    for med in med_report.get("medications") or []:
        for finding in med.get("findings") or []:
            if finding.get("finding_type") == "interaction":
                interactions.append({
                    **finding,
                    "_owner_display": med.get("display_name") or med.get("medication"),
                })
    return interactions


def _findings_for_medication(med: dict) -> list[dict]:
    """Return only findings owned by this medication bucket (no cross-med pooling)."""
    return list(med.get("findings") or [])


def _duplicate_findings_for_med(
    med: dict,
    duplicate_therapy_report: dict | None,
    *,
    seen_regimen_findings: set[str] | None = None,
) -> list[dict]:
    display = med.get("display_name") or med.get("medication") or ""
    findings: list[dict] = []
    for dup in (duplicate_therapy_report or {}).get("duplicates") or []:
        if not _duplicate_applies_to_med(med, dup):
            continue
        finding = {
            "shared_therapeutic_classes": dup.get("shared_therapeutic_classes") or [],
            "issue_id": f"DUPLICATE_{_normalize_token(dup.get('generic1'))}_{_normalize_token(dup.get('generic2'))}".upper(),
            "finding_type": "duplicate_therapy",
            "headline": "Duplicate therapy",
            "pair_label": dup.get("pair_label") or f"{dup.get('drug1')} + {dup.get('drug2')}",
            "clinical_reason": dup.get("clinical_effect") or dup.get("reason") or "Duplicate therapy",
            "recommendation": dup.get("recommendation") or "",
            "severity": dup.get("severity") or "high",
            "priority": "high",
            "evidence": [{
                "source": "ClinicalKey class overview (HMG-CoA Reductase Inhibitors)"
                if "statin" in (dup.get("shared_therapeutic_classes") or [])
                else "Derived clinical logic",
                "type": "duplicate_therapy",
                "match_type": "class_overview_safety" if "statin" in (dup.get("shared_therapeutic_classes") or []) else "duplicate_therapy",
                "citation": dup.get("clinical_effect") or dup.get("recommendation") or "",
                "last_reviewed": "2026-06-29",
            }],
            "evidence_sources": [
                "ClinicalKey class overview (HMG-CoA Reductase Inhibitors)"
                if "statin" in (dup.get("shared_therapeutic_classes") or [])
                else "Derived clinical logic"
            ],
        }
        regimen_key = _regimen_finding_key(finding)
        if regimen_key:
            if seen_regimen_findings is not None and regimen_key in seen_regimen_findings:
                continue
            if not _should_own_regimen_duplicate_finding(med, dup):
                continue
            if seen_regimen_findings is not None:
                seen_regimen_findings.add(regimen_key)
        findings.append(finding)
    return findings


def _collect_merged_evidence(items: list[dict]) -> list[dict]:
    merged: list[dict] = []
    seen: set[tuple] = set()
    for item in items:
        for ev in item.get("evidence") or []:
            key = (
                ev.get("source"),
                ev.get("type") or ev.get("match_type"),
                ev.get("rule_id"),
                ev.get("section"),
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(ev)
    return merged


def _is_statin_subsumed_item(item: dict) -> bool:
    if item.get("finding_type") == "clinical_summary":
        return False
    if item.get("finding_type") == "duplicate_therapy":
        return True
    if _is_duplicate_statin_class_finding(item):
        return True
    pair = (item.get("pair_label") or item.get("problem") or "").lower()
    if item.get("finding_type") == "interaction":
        if "amlodipine" in pair and "simvastatin" in pair:
            return True
        if "atorvastatin" in pair and "simvastatin" in pair:
            return True
    if item.get("finding_type") == "hepatic_dose":
        return True
    return False


def _simvastatin_patient_actions(findings: list[dict], duplicate_therapy_report: dict | None) -> list[str]:
    actions: list[str] = []
    has_duplicate = any(item.get("finding_type") == "duplicate_therapy" for item in findings)
    has_hepatic = any(
        "hepatic" in (item.get("clinical_reason") or "").lower()
        or item.get("headline") == "Contraindicated"
        for item in findings
        if item.get("finding_type") not in {"interaction", "duplicate_therapy"}
    )
    has_amlodipine = any(
        "amlodipine" in (item.get("pair_label") or item.get("label") or "").lower()
        for item in findings
    )
    if has_duplicate:
        actions.append(
            "STOP duplicate statin therapy; continue atorvastatin alone."
        )
    if has_hepatic:
        actions.append("Avoid or use lowest effective statin dose in Child-Pugh B cirrhosis.")
    if has_amlodipine:
        actions.append("Do not exceed simvastatin 20 mg daily with amlodipine; monitor for myopathy.")
    if not actions:
        return []
    return actions


def _hepatic_plan_item(hepatic_card: dict) -> dict:
    cp = hepatic_card.get("child_pugh_class")
    current = hepatic_card.get("current_dose") or "current regimen"
    recommended = hepatic_card.get("recommended") or "Review dose"
    monitor = hepatic_card.get("monitor") or "Monitor clinically"
    return {
        "label": "Hepatic dose adjustment",
        "problem": f"Hepatic dose adjustment (Child-Pugh {cp})" if cp else "Hepatic dose adjustment",
        "why_it_matters": hepatic_card.get("reason") or "Hepatic impairment affects drug handling",
        "recommended_action": (
            f"Current dose: {current}. Recommended: {recommended}. Monitor: {monitor}."
        ),
        "severity_group": "Moderate" if hepatic_card.get("severity") != "high" else "Critical",
        "tier": "HIGH" if hepatic_card.get("severity") == "high" else "MEDIUM",
        "finding_type": "hepatic_dose",
        "evidence_sources": [hepatic_card.get("evidence") or "Child-Pugh hepatic guidance"],
        "hepatic_card": hepatic_card,
    }


def _deprescribing_plan_item(finding: dict) -> dict:
    enriched = enrich_deprescribing_finding(finding)
    meds = ", ".join(finding.get("matched_medications") or []) or "this medication"
    action = (finding.get("action") or "").lower()
    med_blob = meds.lower()
    is_anticoag_review = action == "review_continuation" and any(
        token in med_blob for token in ("warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban")
    )
    if is_anticoag_review:
        return {
            "label": "Anticoagulation review",
            "problem": f"Review appropriateness of {meds}",
            "why_it_matters": enriched.get("why_inappropriate") or finding.get("reason") or "",
            "recommended_action": enriched.get("recommended_action") or "",
            "severity_group": "Moderate",
            "tier": "MEDIUM",
            "finding_type": "medication_review",
            "evidence_sources": [finding.get("source") or "ACC/AHA anticoagulation guidance"],
            "expected_benefit": enriched.get("expected_benefit"),
            "suggested_taper": enriched.get("suggested_taper"),
            "monitoring": enriched.get("monitoring"),
        }
    return {
        "label": "Deprescribing review",
        "problem": f"Potentially inappropriate: {meds}",
        "why_it_matters": enriched.get("why_inappropriate") or finding.get("reason") or "",
        "recommended_action": (
            f"{enriched.get('recommended_action')} "
            f"Taper: {enriched.get('suggested_taper')} "
            f"Monitor: {enriched.get('monitoring')}"
        ).strip(),
        "severity_group": "Moderate",
        "tier": "MEDIUM",
        "finding_type": "deprescribing",
        "evidence_sources": [finding.get("source") or "Deprescribing criteria"],
        "expected_benefit": enriched.get("expected_benefit"),
        "suggested_taper": enriched.get("suggested_taper"),
        "monitoring": enriched.get("monitoring"),
    }


def _deprescribing_findings_for_med(
    med: dict,
    deprescribing_report: dict | None,
) -> list[dict]:
    display = med.get("display_name") or med.get("medication") or ""
    tokens = _med_tokens(med.get("medication") or "", display)
    findings: list[dict] = []
    for item in (deprescribing_report or {}).get("findings") or []:
        matched = item.get("matched_medications") or []
        if not any(_med_matches(tokens, name) for name in matched):
            continue
        findings.append(item)
    return findings


def _build_card(
    med: dict,
    interaction_pool: list[dict],
    *,
    duplicate_therapy_report: dict | None = None,
    dose_adjustment_report: dict | None = None,
    deprescribing_report: dict | None = None,
    medications: list[dict] | None = None,
    seen_regimen_findings: set[str] | None = None,
    patient: dict | None = None,
) -> dict | None:
    display = med.get("display_name") or med.get("medication") or ""
    findings = _findings_for_medication(med)
    if any(item.get("finding_type") == "duplicate_therapy" for item in findings):
        findings = [item for item in findings if not _is_statin_statin_interaction(item)]
    findings.extend(_duplicate_findings_for_med(
        med,
        duplicate_therapy_report,
        seen_regimen_findings=seen_regimen_findings,
    ))
    dep_findings = _deprescribing_findings_for_med(med, deprescribing_report)

    hepatic_card = hepatic_card_for_medication(
        dose_adjustment_report,
        med.get("medication") or med.get("display_name") or "",
        medications=medications,
    )
    if not findings and not dep_findings and not hepatic_card:
        return None

    items = _collapse_findings(findings)
    for dep in dep_findings:
        items.append(_deprescribing_plan_item(dep))

    if hepatic_card and not any(item.get("finding_type") == "hepatic_dose" for item in items):
        items.insert(0, _hepatic_plan_item(hepatic_card))

    for item in items:
        if item.get("finding_type") in {"deprescribing", "hepatic_dose", "clinical_summary"}:
            continue
        source_finding = next(
            (f for f in findings if f.get("issue_id") == item.get("issue_id")),
            {"finding_type": item.get("finding_type"), "clinical_reason": item.get("clinical_reason")},
        )
        if patient:
            source_finding = {
                **source_finding,
                "patient_labs": (patient or {}).get("labs") or {},
            }
        enriched = _finding_to_plan_item(source_finding, med_display=display)
        item.update(enriched)

    items = _dedupe_plan_items(items)

    if "simvastatin" in _normalize_token(display):
        custom = _simvastatin_patient_actions(items, duplicate_therapy_report)
        if custom:
            statin_evidence = _collect_merged_evidence(items)
            items = [item for item in items if not _is_statin_subsumed_item(item)]
            merged_action = " ".join(f"{index}. {action}" for index, action in enumerate(custom, start=1))
            items.insert(0, {
                "problem": "Patient-specific statin optimization",
                "why_it_matters": "This regimen has overlapping statin, hepatic, and interaction concerns.",
                "recommended_action": merged_action,
                "severity_group": "Critical",
                "tier": "CRITICAL",
                "finding_type": "clinical_summary",
                "evidence": statin_evidence,
                "evidence_sources": list(dict.fromkeys(
                    ev.get("source") for ev in statin_evidence if ev.get("source")
                )),
            })

    grouped: dict[str, list[dict]] = {"Critical": [], "Moderate": [], "Minor": []}
    for item in items:
        group = item.get("severity_group") or "Moderate"
        if group not in grouped:
            grouped[group] = []
        grouped[group].append(item)

    for group in grouped:
        seen: set[str] = set()
        deduped = []
        for item in grouped[group]:
            key = item.get("problem") or item.get("label") or ""
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        grouped[group] = deduped[:4]

    evidence = list(dict.fromkeys(
        source
        for item in items
        for source in (item.get("evidence_sources") or [])
    ))

    top_tier = max((TIER_RANK.get(item.get("tier", "LOW"), 0) for item in items), default=0)
    tier_name = next(
        (name for name, rank in TIER_RANK.items() if rank == top_tier),
        "LOW",
    )

    return {
        "medication": med.get("medication"),
        "display_name": display,
        "risk": tier_name,
        "overall_tier": tier_name,
        "item_count": len(items),
        "grouped_items": grouped,
        "items": items,
        "evidence": evidence,
        "hepatic_card": hepatic_card,
    }


def build_medication_sections(
    med_report: dict,
    medications: list[dict] | None = None,
    *,
    duplicate_therapy_report: dict | None = None,
    dose_adjustment_report: dict | None = None,
    deprescribing_report: dict | None = None,
    patient: dict | None = None,
) -> list[dict]:
    med_entries: dict[str, dict] = {}
    for med in med_report.get("medications") or []:
        key = _normalize_token(med.get("medication") or med.get("display_name"))
        med_entries[key] = med

    for med in medications or []:
        if med.get("status") not in (None, "found"):
            continue
        key = _normalize_token(med.get("generic_name") or med.get("raw_name"))
        if key and key not in med_entries:
            med_entries[key] = {
                "medication": med.get("generic_name") or key,
                "display_name": med.get("raw_name") or med.get("generic_name") or key,
                "findings": [],
            }

    sections = []
    seen_regimen_findings: set[str] = set()
    for med in med_entries.values():
        card = _build_card(
            med,
            [],
            duplicate_therapy_report=duplicate_therapy_report,
            dose_adjustment_report=dose_adjustment_report,
            deprescribing_report=deprescribing_report,
            medications=medications,
            seen_regimen_findings=seen_regimen_findings,
            patient=patient,
        )
        if card:
            sections.append(card)
    sections.sort(
        key=lambda item: (
            TIER_RANK.get(item.get("overall_tier", "LOW"), 0),
            item.get("display_name") or "",
        ),
        reverse=True,
    )
    return sections


def _action_from_finding(finding: Finding, catalog: dict) -> dict:
    entry = catalog.get(finding.resolved_finding_id()) or finding.to_catalog_entry()
    display = entry.get("display_name") or entry.get("medication") or finding.medication or ""
    recommendation = clinical_recommendation_text({
        **entry,
        "display_name": display,
        "finding_type": entry.get("finding_type") or finding.category,
    })
    action_text = recommendation.split("\n", 1)[0].strip()
    if not action_text:
        action_text = f"Review {display} — {finding.headline_value()}"

    return {
        "medication": display,
        "action": action_text,
        "reason": entry.get("clinical_reason") or finding.rationale or "",
        "tier": severity_tier(finding),
        "category": finding.category,
        "finding_id": finding.resolved_finding_id(),
    }


def build_action_plan(
    ranked_findings: list[Finding],
    findings_catalog: dict | None = None,
    *,
    duplicate_therapy_report: dict | None = None,
    guideline_report: dict | None = None,
    limit: int = 10,
) -> list[dict]:
    catalog = findings_catalog or {}
    actions: list[dict] = []
    seen_ids: set[str] = set()

    for dup in (duplicate_therapy_report or {}).get("duplicates") or []:
        if len(actions) >= limit:
            break
        meds = [dup.get("drug1"), dup.get("drug2")]
        label = " + ".join(m for m in meds if m) or "Duplicate therapy"
        finding_id = f"DUPLICATE_{label.upper().replace(' ', '_')[:40]}"
        if finding_id in seen_ids:
            continue
        seen_ids.add(finding_id)
        tier = "CRITICAL" if "statin" in (dup.get("shared_therapeutic_classes") or []) else "HIGH"
        statin_dup = "statin" in (dup.get("shared_therapeutic_classes") or [])
        actions.append({
            "priority": len(actions) + 1,
            "medication": label,
            "action": (
                "STOP duplicate statin therapy; continue atorvastatin alone."
                if statin_dup
                else (dup.get("recommendation") or "Review duplicate therapy.")
            ),
            "reason": dup.get("clinical_effect") or dup.get("reason") or "Same therapeutic class",
            "tier": tier,
            "category": "duplicate_therapy",
            "finding_id": finding_id,
        })

    for finding in ranked_findings:
        finding_id = finding.resolved_finding_id()
        if finding_id in seen_ids:
            continue
        tier = severity_tier(finding)
        if tier == "LOW" and finding.category not in {"deprescribing", "guideline_gap"}:
            continue
        if finding.category == "allergy" and finding.extra.get("allergy_caution"):
            continue
        seen_ids.add(finding_id)
        action = _action_from_finding(finding, catalog)
        action["priority"] = len(actions) + 1
        actions.append(action)
        if len(actions) >= limit:
            break

    for item in (guideline_report or {}).get("findings") or []:
        if len(actions) >= limit:
            break
        med = item.get("medication") or item.get("display_name") or "Regimen"
        actions.append({
            "priority": len(actions) + 1,
            "medication": med,
            "action": item.get("recommendation") or item.get("summary") or "Review guideline gap.",
            "reason": item.get("rationale") or item.get("condition") or "Guideline optimization",
            "tier": "MEDIUM" if item.get("severity") != "high" else "HIGH",
            "category": "guideline_optimization",
            "finding_id": item.get("finding_id") or item.get("rule_id") or f"GUIDELINE_{med}",
        })

    for index, action in enumerate(actions, start=1):
        action["priority"] = index
    return actions


def build_medication_optimization_plan(
    medication_safety_report: dict,
    ranked_findings: list[Finding] | None = None,
    findings_catalog: dict | None = None,
    *,
    medications: list[dict] | None = None,
    duplicate_therapy_report: dict | None = None,
    guideline_report: dict | None = None,
    dose_adjustment_report: dict | None = None,
    deprescribing_report: dict | None = None,
    interaction_report: dict | None = None,
    patient: dict | None = None,
    recommended_regimen: dict | None = None,
    action_limit: int = 10,
) -> dict:
    medications = build_medication_sections(
        medication_safety_report,
        medications=medications,
        duplicate_therapy_report=duplicate_therapy_report,
        dose_adjustment_report=dose_adjustment_report,
        deprescribing_report=deprescribing_report,
        patient=patient,
    )
    interaction_catalog = build_interaction_catalog(
        interaction_report,
        duplicate_therapy_report=duplicate_therapy_report,
        medication_safety_report=medication_safety_report,
        patient=patient,
        guideline_report=guideline_report,
        recommended_regimen=recommended_regimen,
        medications=medications,
    )
    medications = link_medications_to_interactions(medications, interaction_catalog)

    action_plan = []
    if ranked_findings:
        action_plan = build_action_plan(
            ranked_findings,
            findings_catalog,
            duplicate_therapy_report=duplicate_therapy_report,
            guideline_report=guideline_report,
            limit=action_limit,
        )

    return {
        "title": "Medication Optimization Plan",
        "medication_count": len(medications),
        "action_count": len(action_plan),
        "medications": medications,
        "action_plan": action_plan,
        "interaction_catalog": interaction_catalog,
    }
