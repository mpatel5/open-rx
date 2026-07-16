"""Canonical interaction objects, explainability graphs, and medication cross-links."""

from __future__ import annotations

import re

from backend.services.reports.evidence_provenance import (
    build_confidence_patient_context,
    build_evidence_summary,
    compute_recommendation_confidence,
    enrich_evidence_for_display,
    format_evidence_provenance,
)
from backend.services.reports.interaction_copy import (
    build_interaction_item_copy,
    interaction_severity_group,
)
from backend.services.reports.regimen_graph import (
    build_contextual_interaction_recommendation,
    build_regimen_network_graph,
    _infer_interaction_likelihood,
)

_STATIN_NAMES = frozenset({
    "atorvastatin", "simvastatin", "rosuvastatin", "pravastatin", "lovastatin", "fluvastatin",
})


def _normalize_token(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip().split()[0] if name else ""


def _pair_key(drug_a: str, drug_b: str) -> tuple[str, str]:
    a = _normalize_token(drug_a)
    b = _normalize_token(drug_b)
    return tuple(sorted([token for token in (a, b) if token]))


def _interaction_id(drug_a: str, drug_b: str) -> str:
    a, b = _pair_key(drug_a, drug_b)
    return f"INT_{a}_{b}".upper()


def _display_name(raw: str | None) -> str:
    token = (raw or "").strip()
    return token[:1].upper() + token[1:] if token else "Medication"


def _outcome_label(reason: str, *, finding_type: str = "interaction") -> str:
    lower = (reason or "").lower()
    if finding_type == "duplicate_therapy" or (
        "duplicate" in lower and "statin" in lower
    ):
        return "Duplicate statin therapy / myopathy risk"
    if "bleeding" in lower or "hemorrhage" in lower or "inr" in lower:
        return "Major GI bleeding"
    if "hyperkalemia" in lower or "potassium" in lower:
        return "Hyperkalemia"
    if "myopathy" in lower or "rhabdo" in lower:
        return "Statin toxicity / myopathy"
    if "hypoglycemia" in lower:
        return "Hypoglycemia"
    if "hypotension" in lower or "blood pressure" in lower:
        return "Hypotension"
    return "Clinical harm"


def _graph_text(drug_a: str, drug_b: str, outcome: str) -> str:
    left = _display_name(drug_a)
    right = _display_name(drug_b)
    return "\n".join([
        left,
        "      \\",
        "       \\",
        f"    {right}",
        "         \\",
        "          \\",
        f"       {outcome}",
    ])


def _med_tokens(medication: str, display: str | None = None) -> set[str]:
    tokens: set[str] = set()
    for value in (medication, display):
        for token in re.split(r"[\s/+,;]+", (value or "").lower()):
            if len(token) >= 3:
                tokens.add(token)
    return tokens


def _interaction_applies_to_med(med: dict, interaction: dict) -> bool:
    tokens = _med_tokens(med.get("medication") or "", med.get("display_name"))
    for key in ("drug_a", "drug_b", "drug_a_display", "drug_b_display"):
        token = _normalize_token(interaction.get(key))
        if token and token in tokens:
            return True
    return False


def _entry_from_report_row(
    entry: dict,
    *,
    patient: dict | None = None,
    guideline_report: dict | None = None,
    active_generics: set[str] | None = None,
) -> dict | None:
    drug1 = entry.get("drug1") or entry.get("drug_a") or ""
    drug2 = entry.get("drug2") or entry.get("drug_b") or ""
    if not drug1 or not drug2:
        return None

    pair = _pair_key(drug1, drug2)
    if not pair:
        return None

    reason = (
        entry.get("clinical_significance")
        or entry.get("summary")
        or entry.get("risk")
        or entry.get("clinical_reason")
        or ""
    )
    pair_label = entry.get("pair_label") or f"{drug1} + {drug2}"
    finding_stub = {
        "finding_type": "interaction",
        "pair_label": pair_label,
        "clinical_reason": reason,
        "recommendation": entry.get("recommendation") or entry.get("summary") or "",
        "recommendation_steps": entry.get("recommendation_steps") or [],
        "severity": entry.get("severity") or "moderate",
        "evidence": entry.get("evidence") or [{
            "source": entry.get("source") or "FDA DailyMed",
            "source_type": "label",
            "type": "interaction",
            "reference_url": entry.get("reference_url"),
            "citation": reason,
            "evidence_excerpt": entry.get("evidence_excerpt") or entry.get("summary"),
        }],
    }
    copy = build_interaction_item_copy(finding_stub, drug1)
    outcome = _outcome_label(reason or copy.get("why_it_matters") or "")
    severity_group = interaction_severity_group(finding_stub, drug1)
    recommendation = copy.get("recommended_action") or finding_stub["recommendation"]
    if finding_stub["recommendation_steps"]:
        recommendation = finding_stub["recommendation_steps"][0]
    contextual = build_contextual_interaction_recommendation(
        drug1,
        drug2,
        patient=patient,
        guideline_report=guideline_report,
        active_generics=active_generics,
        default=recommendation,
    )
    if contextual:
        recommendation = contextual
    clinical_effect = copy.get("why_it_matters") or reason
    if {_normalize_token(drug1), _normalize_token(drug2)} == {"lisinopril", "spironolactone"}:
        labs = (patient or {}).get("labs") or {}
        potassium = labs.get("potassium")
        if potassium is not None and float(potassium) >= 5.0:
            outcome = "Hyperkalemia"
            clinical_effect = (
                f"Hyperkalemia triple threat: dual RAAS blockade with serum potassium "
                f"{float(potassium):g}"
            )
            severity_group = "Critical"
            pair_label = (
                f"Hyperkalemia triple: {_display_name(drug1)} + {_display_name(drug2)} "
                f"(K+ {float(potassium):g})"
            )
    evidence = enrich_evidence_for_display(finding_stub["evidence"])
    patient_ctx = build_confidence_patient_context(
        patient,
        finding_type="interaction",
        severity=entry.get("severity") or finding_stub["severity"],
        severity_group=severity_group,
        pair_drugs=(drug1, drug2),
        recommendation=recommendation,
        active_generics=active_generics,
    )
    confidence = compute_recommendation_confidence(evidence, patient_context=patient_ctx)
    likelihood = _infer_interaction_likelihood(
        severity_group=severity_group,
        outcome=outcome,
        patient=patient,
        finding_type="interaction",
    )

    return {
        "interaction_id": _interaction_id(drug1, drug2),
        "drug_a": _normalize_token(drug1),
        "drug_b": _normalize_token(drug2),
        "drug_a_display": _display_name(drug1),
        "drug_b_display": _display_name(drug2),
        "pair_label": pair_label,
        "severity": entry.get("severity") or "moderate",
        "severity_group": severity_group,
        "likelihood": likelihood,
        "outcome": outcome,
        "clinical_effect": clinical_effect,
        "recommendation": recommendation,
        "evidence": evidence,
        "evidence_summary": build_evidence_summary(evidence, patient_context=patient_ctx),
        "recommendation_confidence": confidence,
        "clinical_urgency": confidence.get("clinical_urgency"),
        "confidence_percent": confidence.get("percent"),
        "confidence_label": confidence.get("label"),
        "graph": _graph_text(drug1, drug2, outcome),
        "finding_type": "interaction",
    }


def _entry_from_duplicate(
    dup: dict,
    *,
    patient: dict | None = None,
    active_generics: set[str] | None = None,
) -> dict | None:
    drug1 = dup.get("drug1") or dup.get("generic1") or ""
    drug2 = dup.get("drug2") or dup.get("generic2") or ""
    if not drug1 or not drug2:
        return None
    reason = dup.get("clinical_effect") or dup.get("reason") or "Duplicate therapy"
    finding_stub = {
        "finding_type": "duplicate_therapy",
        "pair_label": dup.get("pair_label") or f"{drug1} + {drug2}",
        "clinical_reason": reason,
        "recommendation": dup.get("recommendation") or "",
        "severity": dup.get("severity") or "high",
        "evidence": [{
            "source": "ClinicalKey class overview (HMG-CoA Reductase Inhibitors)"
            if "statin" in (dup.get("shared_therapeutic_classes") or [])
            else "Derived clinical logic",
            "type": "duplicate_therapy",
            "match_type": "class_overview_safety",
            "citation": reason,
            "last_reviewed": "2026-06-29",
        }],
    }
    copy = build_interaction_item_copy(finding_stub, drug1)
    outcome = _outcome_label(reason, finding_type="duplicate_therapy")
    evidence = enrich_evidence_for_display(finding_stub["evidence"])
    recommendation = copy.get("recommended_action") or finding_stub["recommendation"]
    patient_ctx = build_confidence_patient_context(
        patient,
        finding_type="duplicate_therapy",
        severity="high",
        severity_group="Critical",
        pair_drugs=(drug1, drug2),
        recommendation=recommendation,
        active_generics=active_generics,
    )
    confidence = compute_recommendation_confidence(evidence, patient_context=patient_ctx)
    likelihood = _infer_interaction_likelihood(
        severity_group="Critical",
        outcome=outcome,
        patient=patient,
        finding_type="duplicate_therapy",
    )
    return {
        "interaction_id": _interaction_id(drug1, drug2),
        "drug_a": _normalize_token(drug1),
        "drug_b": _normalize_token(drug2),
        "drug_a_display": _display_name(drug1),
        "drug_b_display": _display_name(drug2),
        "pair_label": finding_stub["pair_label"],
        "severity": "high",
        "severity_group": "Critical",
        "likelihood": likelihood,
        "outcome": outcome,
        "clinical_effect": copy.get("why_it_matters") or reason,
        "recommendation": recommendation,
        "evidence": evidence,
        "evidence_summary": build_evidence_summary(evidence, patient_context=patient_ctx),
        "recommendation_confidence": confidence,
        "clinical_urgency": confidence.get("clinical_urgency"),
        "confidence_percent": confidence.get("percent"),
        "confidence_label": confidence.get("label"),
        "graph": _graph_text(drug1, drug2, outcome),
        "finding_type": "duplicate_therapy",
    }


def build_interaction_catalog(
    interaction_report: dict | None,
    *,
    duplicate_therapy_report: dict | None = None,
    medication_safety_report: dict | None = None,
    patient: dict | None = None,
    guideline_report: dict | None = None,
    recommended_regimen: dict | None = None,
    medications: list[dict] | None = None,
) -> dict:
    """One canonical object per drug pair; medications link here instead of duplicating blocks."""
    by_pair: dict[tuple[str, str], dict] = {}

    active_generics = {
        re.sub(r"[^a-z0-9]+", " ", (med.get("generic_name") or med.get("raw_name") or "").lower()).strip().split()[0]
        for med in (medications or [])
        if (med.get("generic_name") or med.get("raw_name"))
    }

    for entry in (interaction_report or {}).get("interactions") or []:
        built = _entry_from_report_row(
            entry,
            patient=patient,
            guideline_report=guideline_report,
            active_generics=active_generics,
        )
        if not built:
            continue
        key = tuple(sorted([built["drug_a"], built["drug_b"]]))
        if key not in by_pair:
            by_pair[key] = built

    if not by_pair and medication_safety_report:
        for med in medication_safety_report.get("medications") or []:
            for finding in med.get("findings") or []:
                if finding.get("finding_type") != "interaction":
                    continue
                pair_label = finding.get("pair_label") or finding.get("headline") or ""
                parts = re.split(r"\s*\+\s*|\s*↔\s*", pair_label)
                if len(parts) != 2:
                    continue
                built = _entry_from_report_row({
                    "drug1": parts[0].strip(),
                    "drug2": parts[1].strip(),
                    "pair_label": pair_label,
                    "clinical_significance": finding.get("clinical_reason"),
                    "recommendation": finding.get("recommendation"),
                    "severity": finding.get("severity"),
                    "evidence": finding.get("evidence"),
                }, patient=patient, guideline_report=guideline_report, active_generics=active_generics)
                if built:
                    by_pair[tuple(sorted([built["drug_a"], built["drug_b"]]))] = built

    for dup in (duplicate_therapy_report or {}).get("duplicates") or []:
        built = _entry_from_duplicate(dup, patient=patient, active_generics=active_generics)
        if not built:
            continue
        by_pair[tuple(sorted([built["drug_a"], built["drug_b"]]))] = built

    interactions = list(by_pair.values())
    interactions.sort(
        key=lambda item: (
            {"Critical": 3, "Moderate": 2, "Minor": 1}.get(item.get("severity_group"), 0),
            item.get("pair_label") or "",
        ),
        reverse=True,
    )
    network_graph = build_regimen_network_graph(
        interactions,
        patient=patient,
        recommended_regimen=recommended_regimen,
    )
    return {
        "title": "Interaction Catalog",
        "interaction_count": len(interactions),
        "interactions": interactions,
        "regimen_network": network_graph,
    }


def link_medications_to_interactions(
    medications: list[dict],
    catalog: dict,
) -> list[dict]:
    interactions = catalog.get("interactions") or []
    catalog_ids = {item["interaction_id"] for item in interactions}

    for med in medications:
        links = [
            {
                "interaction_id": item["interaction_id"],
                "pair_label": item["pair_label"],
                "severity_group": item.get("severity_group"),
                "outcome": item.get("outcome"),
            }
            for item in interactions
            if _interaction_applies_to_med(med, item)
        ]
        med["linked_interactions"] = links

        filtered_items = []
        for plan_item in med.get("items") or []:
            issue_id = plan_item.get("issue_id") or ""
            if plan_item.get("finding_type") in {"interaction", "duplicate_therapy"}:
                continue
            if issue_id.startswith("INT_") and issue_id in catalog_ids:
                continue
            filtered_items.append(plan_item)
        med["items"] = filtered_items

        grouped = med.get("grouped_items") or {"Critical": [], "Moderate": [], "Minor": []}
        for group_name in list(grouped.keys()):
            grouped[group_name] = [
                item for item in grouped[group_name]
                if item.get("finding_type") not in {"interaction", "duplicate_therapy"}
            ]

        for link in links:
            group = link.get("severity_group") or "Moderate"
            if group not in grouped:
                grouped[group] = []
            ref = {
                "problem": link["pair_label"],
                "label": f"→ {link['interaction_id']}",
                "finding_type": "interaction_ref",
                "recommended_action": (
                    f"See Interaction Catalog — {link.get('outcome')}"
                    if link.get("outcome")
                    else "See Interaction Catalog"
                ),
                "severity_group": group,
                "interaction_id": link["interaction_id"],
            }
            if not any(item.get("interaction_id") == link["interaction_id"] for item in grouped[group]):
                grouped[group].insert(0, ref)

        med["grouped_items"] = grouped

    return medications


def _priority_rank(priority: str | None) -> int:
    return {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}.get(priority or "Low", 9)


def _actionable_rec_ids_for_pair(
    recommendation_registry: dict | None,
    drug_a: str | None,
    drug_b: str | None,
) -> list[str]:
    """REC IDs safe to cite in the interaction catalog — never continue_therapy stubs."""
    tokens = {_normalize_token(drug_a), _normalize_token(drug_b)} - {""}
    if not tokens:
        return []

    actionable = [
        rec for rec in (recommendation_registry or {}).get("recommendations") or []
        if rec.get("type") in {"medication_change", "monitoring"}
        and rec.get("medication_token") in tokens
    ]
    actionable.sort(
        key=lambda rec: (
            _priority_rank(rec.get("priority")),
            rec.get("id") or "",
        ),
    )
    return [rec["id"] for rec in actionable if rec.get("id")]


def format_interaction_catalog_text(
    catalog: dict,
    *,
    recommendation_registry: dict | None = None,
) -> list[str]:
    interactions = catalog.get("interactions") or []
    network = catalog.get("regimen_network") or ""
    if not interactions and not network:
        return []

    title = catalog.get("title") or "Interaction Catalog"
    lines = [title, "=" * len(title), ""]

    if network:
        lines.extend(["Regimen Network", "---------------", network, ""])

    for item in interactions:
        lines.append(f"Interaction: {item.get('pair_label') or 'Drug pair'}")
        lines.append(f"Severity: {item.get('severity_group') or item.get('severity') or 'Moderate'}")
        if item.get("likelihood"):
            lines.append(f"Likelihood: {item['likelihood']}")
        related_recs = _actionable_rec_ids_for_pair(
            recommendation_registry,
            item.get("drug_a"),
            item.get("drug_b"),
        )
        if related_recs:
            lines.append(f"Action: {related_recs[0]}")
        else:
            lines.append("Action: Review interaction (no regimen change recommended)")
        confidence = item.get("recommendation_confidence") or {}
        if confidence.get("percent") is not None:
            from backend.services.reports.evidence_provenance import confidence_label_from_percent
            label = confidence_label_from_percent(confidence["percent"])
            lines.append(f"Confidence: {confidence['percent']:g}% ({label})")
        urgency = confidence.get("clinical_urgency")
        if urgency:
            lines.append(f"Clinical urgency: {urgency}")
        lines.append("")
        lines.append("Graph")
        lines.append(item.get("graph") or "")
        lines.append("")
        if item.get("clinical_effect"):
            lines.append(f"Clinical effect: {item['clinical_effect']}")
        if item.get("recommendation"):
            lines.append(f"Recommendation: {item['recommendation']}")
        lines.append("")
        from backend.services.reports.evidence_provenance import format_evidence_concise
        concise = format_evidence_concise(item.get("evidence") or [], include_confidence=False)
        if concise:
            sources = list(dict.fromkeys(
                (ev.get("source") or "").split(":")[0].strip()
                for ev in (item.get("evidence") or [])
                if ev.get("source")
            ))[:4]
            if sources:
                lines.append(f"Evidence: {' · '.join(sources)}")
            else:
                lines.append("Evidence")
                for row in concise[:2]:
                    lines.append(f"  {row}")
        if confidence.get("percent") is not None and confidence.get("rationale"):
            lines.append("  Based on:")
            for reason in (confidence.get("rationale") or [])[:4]:
                lines.append(f"    ✓ {reason}")
        lines.append("")
    return lines
