"""Attach clinical context to recommendation registry — master confidence, problems, graph."""

from __future__ import annotations

import re

from backend.services.reports.evidence_objects import dedupe_evidence_source_names
from backend.services.reports.knowledge_graph_export import export_knowledge_graph
from backend.services.reports.recommendation_lifecycle import finalize_recommendation
from backend.services.reports.evidence_provenance import confidence_label_from_percent
from backend.services.reports.medication_disposition import attach_medication_dispositions
from backend.services.reports.monitoring_score import compute_monitoring_score
from backend.services.reports.recommendation_evolution import evolve_registry_from_status
from backend.services.reports.recommendation_sorting import sort_recommendations_for_workflow

_PRIORITY_RANK = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}


def _normalize_token(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip().split()[0] if name else ""


def _priority_rank(priority: str | None) -> int:
    return _PRIORITY_RANK.get(priority or "Low", 9)


def resolve_master_confidence(
    rec: dict,
    *,
    interaction_catalog: dict | None = None,
) -> dict:
    """One confidence value per REC — prefer highest interaction-linked score."""
    token = rec.get("medication_token") or _normalize_token(rec.get("medication"))
    best = dict(rec.get("confidence") or {})
    best_pct = best.get("percent") or 0

    for item in (interaction_catalog or {}).get("interactions") or []:
        if token not in {item.get("drug_a"), item.get("drug_b")}:
            continue
        confidence = item.get("recommendation_confidence") or {}
        pct = confidence.get("percent") or 0
        if pct > best_pct:
            best = dict(confidence)
            best_pct = pct
            best["source"] = item.get("pair_label") or item.get("recommendation")

    if best:
        best["master"] = True
    return best


def _problems_for_med(med_card: dict) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()
    for group in ("Critical", "Moderate", "Minor"):
        for item in (med_card.get("grouped_items") or {}).get(group) or []:
            headline = item.get("problem") or item.get("label")
            if headline and headline not in seen:
                seen.add(headline)
                problems.append(headline)
    if not problems:
        for item in med_card.get("items") or []:
            headline = item.get("problem") or item.get("label")
            if headline and headline not in seen:
                seen.add(headline)
                problems.append(headline)
    return problems[:8]


def _collapsed_evidence_sources(rec: dict, med_card: dict | None) -> list[str]:
    raw: list[str] = []
    for ev in rec.get("evidence") or []:
        source = ev.get("source")
        if source:
            raw.append(source)
    if med_card:
        raw.extend(med_card.get("evidence") or [])
    return dedupe_evidence_source_names(raw)


def _consolidate_follow_up_tasks(registry: dict) -> None:
    """Monitoring tasks live on child RECs — parents only reference them."""
    for rec in registry.get("recommendations") or []:
        if rec.get("type") != "medication_change":
            continue
        enables = rec.get("enables") or []
        if enables:
            rec["follow_up_tasks"] = list(enables)
            rec["monitoring"] = []


def build_task_management(registry: dict | None) -> dict:
    """Re-export — lifecycle module owns task buckets."""
    from backend.services.reports.recommendation_lifecycle import build_task_management as _build
    return _build(registry)


def _graph_nodes_for_med(token: str, global_graph: dict | None) -> list[str]:
    nodes: list[str] = []
    for branch in (global_graph or {}).get("branches") or []:
        for path in branch.get("paths") or []:
            if any(token in step.lower() for step in path):
                nodes.extend(path)
    return list(dict.fromkeys(nodes))[:12]


def enrich_recommendation_registry(
    registry: dict,
    *,
    medication_sections: list[dict] | None = None,
    interaction_catalog: dict | None = None,
    recommended_regimen: dict | None = None,
    patient: dict | None = None,
    lab_assessment: dict | None = None,
    visit_date: str | None = None,
) -> dict:
    """Enrich REC objects with problems, master confidence, collapsed evidence, graph nodes."""
    med_by_token = {
        _normalize_token(card.get("medication") or card.get("display_name")): card
        for card in (medication_sections or [])
    }
    global_graph = (recommended_regimen or {}).get("global_reasoning_graph") or {}
    graph_export = export_knowledge_graph(
        global_graph,
        recommendations=registry.get("recommendations"),
    )

    for rec in registry.get("recommendations") or []:
        token = rec.get("medication_token") or _normalize_token(rec.get("medication"))
        med_card = med_by_token.get(token)
        rec["confidence"] = resolve_master_confidence(rec, interaction_catalog=interaction_catalog)
        if rec.get("confidence", {}).get("percent") is not None:
            rec["confidence"]["label"] = confidence_label_from_percent(rec["confidence"]["percent"])
        rec["problems"] = _problems_for_med(med_card) if med_card else []
        rec["evidence_collapsed"] = _collapsed_evidence_sources(rec, med_card)
        rec["graph_nodes"] = _graph_nodes_for_med(token, global_graph)
        if rec.get("type") == "medication_change" and not rec.get("monitoring") and med_card:
            monitoring: list[str] = []
            for item in med_card.get("items") or []:
                value = item.get("monitoring") or item.get("follow_up")
                if value and value not in monitoring:
                    monitoring.append(str(value))
            if monitoring:
                rec["monitoring"] = monitoring[:5]

    _consolidate_follow_up_tasks(registry)
    finalized: list[dict] = []
    visit = registry.get("visit_date")
    for rec in registry.get("recommendations") or []:
        finalized.append(finalize_recommendation(rec, visit_date=visit))
    registry["recommendations"] = finalized
    all_recs = sort_recommendations_for_workflow(list(registry.get("recommendations") or []))
    registry["all_recommendations"] = all_recs
    registry["priority_recommendations"] = [
        rec for rec in all_recs if rec.get("type") == "medication_change"
    ]
    registry["task_management"] = build_task_management(registry)
    registry = evolve_registry_from_status(
        registry,
        patient=patient,
        lab_assessment=lab_assessment,
        visit_date=visit_date or registry.get("visit_date"),
    )
    all_recs = sort_recommendations_for_workflow(list(registry.get("recommendations") or []))
    registry["all_recommendations"] = all_recs
    registry["priority_recommendations"] = [
        rec for rec in all_recs if rec.get("type") == "medication_change"
    ]
    registry["monitoring_score"] = compute_monitoring_score(
        registry,
        patient=patient,
        lab_assessment=lab_assessment,
        visit_date=visit_date or registry.get("visit_date"),
    )
    registry["knowledge_graph"] = graph_export
    attach_medication_dispositions(
        registry,
        recommended_regimen=recommended_regimen,
        medication_sections=medication_sections,
    )
    return registry


def enrich_medication_sections(
    sections: list[dict],
    registry: dict,
) -> list[dict]:
    """Attach primary REC id and risk tier to medication cards for presentation."""
    by_med = registry.get("by_medication") or {}
    rec_by_id = registry.get("by_id") or {}
    enriched: list[dict] = []
    for card in sections:
        token = _normalize_token(card.get("medication") or card.get("display_name"))
        rec_id = by_med.get(token)
        rec = rec_by_id.get(rec_id) if rec_id else None
        row = dict(card)
        row["recommendation_id"] = rec_id
        if rec:
            row["priority"] = rec.get("priority")
            row["urgency"] = rec.get("urgency")
            row["recommendation_type"] = rec.get("type")
            row["overall_tier"] = (rec.get("priority") or card.get("overall_tier") or "LOW").upper()
            row["risk"] = row["overall_tier"]
            row["problems"] = rec.get("problems") or _problems_for_med(card)
            row["master_confidence"] = rec.get("confidence")
            enriched.append(row)

    enriched.sort(
        key=lambda item: (
            _priority_rank(
                (rec_by_id.get(item.get("recommendation_id") or "") or {}).get("priority")
                or item.get("priority")
                or "Low",
            ),
            item.get("display_name") or "",
        ),
    )
    return enriched
