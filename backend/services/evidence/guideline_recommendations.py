"""
OpenRx Module: Guideline Recommendations (Structured)

HARDCODED
----------
• Topic-to-evidence matching and recommendation assembly logic

CURATED
-------
• data/reference/guideline_routes/guideline_recommendation_topics.json

DYNAMIC
-------
• Condition-routed RAG evidence and risk calculator scores at runtime
"""

from __future__ import annotations

import re

from backend.reference_db import load_guideline_recommendation_topics_catalog
from backend.services.reports.clinical_text import truncate_excerpt

CALCULATOR_SCORE_KEYS = {
    "cha2ds2_vasc": ("cha2ds2_vasc", "score"),
    "has_bled": ("has_bled", "score"),
    "egfr": ("ckd_epi_egfr", "egfr_ml_min_1_73m2"),
    "crcl": ("cockcroft_gault_crcl", "crcl_ml_min"),
}


def _normalize(value: str | None) -> str:
    return (value or "").strip().lower()


def _extract_patient_context(risk_calculators: dict | None, patient: dict | None) -> dict:
    context: dict[str, float | int] = {}
    risk_calculators = risk_calculators or {}
    patient = patient or {}
    labs = patient.get("labs") or {}

    for context_key, (calc_id, result_key) in CALCULATOR_SCORE_KEYS.items():
        result = risk_calculators.get(calc_id) or {}
        value = result.get(result_key)
        if value is not None:
            context[context_key] = value

    if "egfr" not in context and labs.get("egfr") is not None:
        context["egfr"] = labs["egfr"]
    if "crcl" not in context and labs.get("crcl") is not None:
        context["crcl"] = labs["crcl"]

    return context


def _format_context_template(template: str, context: dict) -> str | None:
    if not template:
        return None
    try:
        return template.format(**context)
    except KeyError:
        return None


def _topic_terms(topic: dict) -> set[str]:
    boost = topic.get("query_boost") or ""
    return {term for term in re.split(r"[\s,]+", _normalize(boost)) if len(term) > 2}


def _evidence_topic_score(evidence: dict, topic: dict) -> float:
    text = _normalize(
        " ".join([
            evidence.get("text") or "",
            evidence.get("recommendation_hint") or "",
            evidence.get("excerpt_display") or "",
        ])
    )
    if not text:
        return 0.0
    terms = _topic_terms(topic)
    if not terms:
        return float(evidence.get("similarity") or 0)
    hits = sum(1 for term in terms if term in text)
    return hits * 0.15 + float(evidence.get("similarity") or 0)


def _best_evidence_for_topic(route_evidence: list[dict], topic: dict) -> dict | None:
    if not route_evidence:
        return None
    ranked = sorted(
        route_evidence,
        key=lambda item: _evidence_topic_score(item, topic),
        reverse=True,
    )
    best = ranked[0]
    if _evidence_topic_score(best, topic) <= 0 and topic.get("query_boost"):
        return None
    return best


def _public_evidence(evidence: dict | None) -> dict | None:
    if not evidence:
        return None
    return {
        "document_title": evidence.get("document_title"),
        "source_url": evidence.get("source_url"),
        "similarity": evidence.get("similarity"),
        "excerpt_display": evidence.get("excerpt_display") or truncate_excerpt(evidence.get("text")),
        "recommendation_hint": evidence.get("recommendation_hint"),
    }


def _score_gate_recommendation(topic: dict, context: dict) -> str | None:
    gate = topic.get("score_gates") or {}
    if not gate:
        return None
    calc_key = gate.get("calculator")
    if calc_key == "cha2ds2_vasc":
        score = context.get("cha2ds2_vasc")
    else:
        score = context.get(calc_key)
    if score is None:
        return None
    threshold = gate.get("gte")
    if threshold is not None and score < threshold:
        return None
    template = gate.get("recommendation_when_met")
    if not template:
        return None
    try:
        return template.format(**context)
    except KeyError:
        return template.replace("{cha2ds2_vasc}", str(score))


def _build_topic_recommendation(
    route: dict,
    topic: dict,
    *,
    route_evidence: list[dict],
    context: dict,
) -> dict:
    evidence = _best_evidence_for_topic(route_evidence, topic)
    recommendation_parts = [topic.get("curated_recommendation") or topic.get("title") or ""]

    gated = _score_gate_recommendation(topic, context)
    if gated:
        recommendation_parts.append(gated)

    context_note = _format_context_template(topic.get("context_template"), context)
    if context_note:
        recommendation_parts.append(context_note)

    if evidence and evidence.get("recommendation_hint"):
        hint = evidence["recommendation_hint"]
        if hint not in recommendation_parts[0]:
            recommendation_parts.append(hint)

    recommendation = " ".join(part.strip() for part in recommendation_parts if part and part.strip())

    if evidence:
        status = "supported"
    elif route.get("status") == "source_not_indexed":
        status = "clinical_context_only" if gated or context_note else "pending_index"
    else:
        status = "clinical_context_only"

    return {
        "recommendation_id": f"{route.get('route_id')}_{topic.get('topic_id')}",
        "route_id": route.get("route_id"),
        "topic_id": topic.get("topic_id"),
        "topic": topic.get("title"),
        "condition": route.get("matched_condition") or route.get("display_name"),
        "guideline": {
            "society": route.get("society"),
            "title": route.get("guideline_title"),
        },
        "recommendation": recommendation,
        "patient_context": context or None,
        "evidence": _public_evidence(evidence),
        "status": status,
    }


def _default_topic_recommendation(route: dict, route_evidence: list[dict]) -> dict | None:
    if not route_evidence:
        return None
    best = max(route_evidence, key=lambda item: item.get("similarity", 0))
    hint = best.get("recommendation_hint") or best.get("excerpt_display")
    if not hint:
        return None
    return {
        "recommendation_id": f"{route.get('route_id')}_retrieved",
        "route_id": route.get("route_id"),
        "topic_id": "retrieved",
        "topic": route.get("display_name"),
        "condition": route.get("matched_condition") or route.get("display_name"),
        "guideline": {
            "society": route.get("society"),
            "title": route.get("guideline_title"),
        },
        "recommendation": hint,
        "patient_context": None,
        "evidence": _public_evidence(best),
        "status": "retrieved",
    }


def build_guideline_recommendations(
    *,
    guideline_routes: list[dict] | None,
    guideline_evidence: list[dict] | None = None,
    risk_calculators: dict | None = None,
    patient: dict | None = None,
) -> dict:
    catalog = load_guideline_recommendation_topics_catalog()
    topics_by_route = catalog.get("topics_by_route") or {}
    context = _extract_patient_context(risk_calculators, patient)

    evidence_by_route: dict[str, list[dict]] = {}
    for item in guideline_evidence or []:
        route_id = item.get("route_id")
        if not route_id:
            continue
        evidence_by_route.setdefault(route_id, []).append(item)

    recommendations: list[dict] = []
    by_route: dict[str, list[dict]] = {}

    for route in guideline_routes or []:
        route_id = route.get("route_id")
        if not route_id:
            continue
        route_evidence = list(route.get("evidence") or []) + evidence_by_route.get(route_id, [])
        route_topics = topics_by_route.get(route_id) or []

        route_recommendations: list[dict] = []
        if route_topics:
            for topic in route_topics:
                rec = _build_topic_recommendation(
                    route,
                    topic,
                    route_evidence=route_evidence,
                    context=context,
                )
                route_recommendations.append(rec)
        else:
            fallback = _default_topic_recommendation(route, route_evidence)
            if fallback:
                route_recommendations.append(fallback)

        if not route_recommendations and route.get("status") == "source_not_indexed":
            route_recommendations.append({
                "recommendation_id": f"{route_id}_pending_index",
                "route_id": route_id,
                "topic_id": "pending_index",
                "topic": route.get("display_name"),
                "condition": route.get("matched_condition") or route.get("display_name"),
                "guideline": {
                    "society": route.get("society"),
                    "title": route.get("guideline_title"),
                },
                "recommendation": (
                    f"Guideline source for {route.get('display_name')} is not indexed yet. "
                    "Rebuild the guideline index to attach evidence."
                ),
                "patient_context": context or None,
                "evidence": None,
                "status": "pending_index",
            })

        by_route[route_id] = route_recommendations
        recommendations.extend(route_recommendations)

    return {
        "recommendation_count": len(recommendations),
        "recommendations": recommendations,
        "by_route": by_route,
    }
