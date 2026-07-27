"""
OpenRx Module: Condition Router (Guideline RAG)

HARDCODED
----------
• Route matching logic (keyword groups, lab triggers, route exclusion)

CURATED
-------
• data/reference/guideline_routes/guideline_route_profiles.json (routing profiles only)

DYNAMIC
-------
• Indexed source bindings resolved from data/mappings/guideline_evidence_index_report.json
  and crawler seeds at load time
• Patient conditions, labs, and medication list at retrieval time
"""

from __future__ import annotations

from backend.services.evidence.guideline_route_catalog import load_guideline_routes_catalog
from backend.services.clinical.allergy_detection import _normalize


def _conditions_blob(conditions: list[str]) -> str:
    return " ".join(_normalize(item) for item in conditions if item)


def _keyword_group_matches(blob: str, keywords: list[str]) -> bool:
    return any(keyword in blob for keyword in keywords if keyword)


def _lab_triggers_match(route: dict, patient: dict | None) -> bool:
    triggers = route.get("lab_triggers") or {}
    if not triggers:
        return False
    labs = (patient or {}).get("labs") or {}
    egfr_lt = triggers.get("egfr_lt")
    if egfr_lt is not None and labs.get("egfr") is not None:
        return float(labs["egfr"]) < float(egfr_lt)
    return False


def _route_matches(route: dict, conditions: list[str], patient: dict | None) -> str | None:
    patient = patient or {}
    for flag in route.get("patient_flags") or []:
        if patient.get(flag) is True:
            return flag.replace("_", " ").title()

    blob = _conditions_blob(conditions)
    if not blob and not patient.get("labs"):
        return None

    groups = route.get("requires_all_keyword_groups") or []
    if groups:
        group_matches: list[bool] = []
        for group in groups:
            group_matches.append(_keyword_group_matches(blob, group))
        if route.get("lab_triggers") and not group_matches[-1]:
            group_matches[-1] = _lab_triggers_match(route, patient)
        if not all(group_matches):
            return None
        for condition in conditions:
            normalized = _normalize(condition)
            if normalized:
                return condition
        if route.get("lab_triggers") and _lab_triggers_match(route, patient):
            return "CKD (lab-triggered)"
        return "Matched condition"

    keywords = route.get("condition_keywords") or []
    for condition in conditions:
        normalized = _normalize(condition)
        if any(keyword in normalized for keyword in keywords if keyword):
            return condition
        if any(keyword in blob for keyword in keywords if keyword):
            return condition
    return None


def resolve_active_routes(
    conditions: list[str],
    patient: dict | None = None,
) -> list[dict]:
    catalog = load_guideline_routes_catalog()
    routes = catalog.get("routes") or []
    active: list[dict] = []

    for route in sorted(routes, key=lambda item: item.get("priority", 0), reverse=True):
        matched_condition = _route_matches(route, conditions, patient)
        if not matched_condition:
            continue
        active.append({**route, "matched_condition": matched_condition})

    active_ids = {route.get("route_id") for route in active}
    return [
        route
        for route in active
        if not any(
            dependent_route_id in active_ids
            for dependent_route_id in (route.get("exclude_when_routes") or [])
        )
    ]


def metadata_matches_route(metadata: dict, route: dict) -> bool:
    filters = route.get("indexed_sources") or []
    if not filters:
        return True

    guideline_id = (metadata.get("guideline_id") or "").lower()
    source_url = (metadata.get("source_url") or "").lower()
    document_title = (metadata.get("document_title") or "").lower()

    for rule in filters:
        rule_guideline_id = (rule.get("guideline_id") or "").lower()
        if rule_guideline_id and rule_guideline_id == guideline_id:
            return True
        url_part = (rule.get("source_url_contains") or "").lower()
        if url_part and url_part in source_url:
            return True
        title_part = (rule.get("document_title_contains") or "").lower()
        if title_part and title_part in document_title:
            return True
    return False
