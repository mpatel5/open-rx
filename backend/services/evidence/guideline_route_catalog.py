"""
Dynamic guideline route catalog.

Route *profiles* (condition keywords, patient flags, query focus) live in
``guideline_route_profiles.json``. Indexed source bindings are resolved at load
time from the governed evidence index report and crawler seed list so new
guideline packages attach without hand-editing ``indexed_sources`` arrays.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT, REFERENCE_DATA_DIR

PROFILES_PATH = REFERENCE_DATA_DIR / "guideline_routes" / "guideline_route_profiles.json"
LEGACY_ROUTES_PATH = REFERENCE_DATA_DIR / "guideline_routes" / "guideline_routes.json"
INDEX_REPORT_PATH = PROJECT_ROOT / "data" / "mappings" / "guideline_evidence_index_report.json"

_PROFILE_FIELDS = {
    "route_id",
    "display_name",
    "society",
    "guideline_title",
    "condition_keywords",
    "requires_all_keyword_groups",
    "patient_flags",
    "lab_triggers",
    "query_focus",
    "priority",
    "exclude_when_routes",
}


def _normalize_token(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _crawler_guidelines() -> list[dict[str, Any]]:
    try:
        from backend.services.evidence.guidelines_crawler import SOURCES
    except Exception:
        return []

    return [
        {
            "guideline_id": source.get("guideline_id"),
            "source_url": source.get("url"),
            "title": source.get("title"),
            "category": source.get("category"),
        }
        for source in SOURCES
        if source.get("guideline_id")
    ]


def _indexed_guidelines() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if INDEX_REPORT_PATH.exists():
        report = _load_json(INDEX_REPORT_PATH)
        for item in (report.get("summary") or {}).get("indexed") or []:
            if not isinstance(item, dict) or not item.get("guideline_id"):
                continue
            rows.append(
                {
                    "guideline_id": item["guideline_id"],
                    "source_url": item.get("source_url") or "",
                    "title": item.get("title") or "",
                    "category": "",
                }
            )

    seen = {str(row["guideline_id"]).lower() for row in rows}
    for source in _crawler_guidelines():
        guideline_id = str(source.get("guideline_id") or "").lower()
        if guideline_id and guideline_id not in seen:
            rows.append(source)
            seen.add(guideline_id)
    return rows


def _source_filter_entry(rule: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {}
    if rule.get("guideline_id"):
        entry["guideline_id"] = rule["guideline_id"]
    if rule.get("source_url_contains"):
        entry["source_url_contains"] = rule["source_url_contains"]
    if rule.get("document_title_contains"):
        entry["document_title_contains"] = rule["document_title_contains"]
    return entry


def _legacy_profile_from_route(route: dict[str, Any]) -> dict[str, Any]:
    profile = {key: route[key] for key in _PROFILE_FIELDS if key in route}
    indexed_sources = route.get("indexed_sources") or []
    guideline_ids = [
        str(rule["guideline_id"])
        for rule in indexed_sources
        if isinstance(rule, dict) and rule.get("guideline_id")
    ]
    url_filters = [
        rule["source_url_contains"]
        for rule in indexed_sources
        if isinstance(rule, dict) and rule.get("source_url_contains")
    ]
    title_filters = [
        rule["document_title_contains"]
        for rule in indexed_sources
        if isinstance(rule, dict) and rule.get("document_title_contains")
    ]

    route_id = str(route.get("route_id") or "")
    if guideline_ids and not url_filters and not title_filters and len(guideline_ids) == 1:
        token = route_id.replace("_", "")
        guideline_id = guideline_ids[0].lower()
        if token and token in guideline_id:
            profile["bind"] = {"guideline_id_contains": [route_id]}
        else:
            profile["bind"] = {"guideline_ids": guideline_ids}
    elif guideline_ids and not url_filters and not title_filters:
        profile["bind"] = {"guideline_ids": guideline_ids}
    elif indexed_sources:
        profile["source_filters"] = [
            _source_filter_entry(rule)
            for rule in indexed_sources
            if isinstance(rule, dict)
        ]
    return profile


def _load_route_profiles() -> list[dict[str, Any]]:
    if PROFILES_PATH.exists():
        payload = _load_json(PROFILES_PATH)
        profiles = payload.get("profiles") or []
        return [profile for profile in profiles if isinstance(profile, dict)]

    if LEGACY_ROUTES_PATH.exists():
        legacy = _load_json(LEGACY_ROUTES_PATH)
        return [
            _legacy_profile_from_route(route)
            for route in (legacy.get("routes") or [])
            if isinstance(route, dict)
        ]

    return []


def _guideline_matches_bind(guideline: dict[str, Any], bind: dict[str, Any]) -> bool:
    guideline_id = str(guideline.get("guideline_id") or "").lower()
    title = _normalize_token(str(guideline.get("title") or ""))
    source_url = str(guideline.get("source_url") or "").lower()

    for exact in bind.get("guideline_ids") or []:
        if guideline_id == str(exact).lower():
            return True

    for fragment in bind.get("guideline_id_contains") or []:
        if str(fragment).lower().replace("_", "") in guideline_id.replace("_", ""):
            return True

    for fragment in bind.get("title_contains") or []:
        if str(fragment).lower() in title:
            return True

    for fragment in bind.get("source_url_contains") or []:
        if str(fragment).lower() in source_url:
            return True

    return False


def _resolve_indexed_sources(profile: dict[str, Any], guidelines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    explicit_filters = profile.get("source_filters") or []
    if explicit_filters:
        return [_source_filter_entry(rule) for rule in explicit_filters if isinstance(rule, dict)]

    bind = profile.get("bind") or {}
    if bind:
        matched: list[dict[str, Any]] = []
        for guideline in guidelines:
            if _guideline_matches_bind(guideline, bind):
                matched.append({"guideline_id": guideline["guideline_id"]})
        if matched:
            return matched

    route_id = str(profile.get("route_id") or "")
    keywords = [_normalize_token(keyword) for keyword in (profile.get("condition_keywords") or [])]
    inferred: list[dict[str, Any]] = []
    for guideline in guidelines:
        guideline_id = str(guideline.get("guideline_id") or "").lower()
        title = _normalize_token(str(guideline.get("title") or ""))
        if route_id and route_id.replace("_", "") in guideline_id.replace("_", ""):
            inferred.append({"guideline_id": guideline["guideline_id"]})
            continue
        if any(keyword and keyword in title for keyword in keywords if len(keyword) >= 4):
            inferred.append({"guideline_id": guideline["guideline_id"]})

    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in inferred:
        guideline_id = str(entry.get("guideline_id") or "")
        if guideline_id and guideline_id not in seen:
            seen.add(guideline_id)
            deduped.append(entry)
    return deduped


def _build_route(profile: dict[str, Any], guidelines: list[dict[str, Any]]) -> dict[str, Any]:
    route = {key: profile[key] for key in _PROFILE_FIELDS if key in profile}
    route["indexed_sources"] = _resolve_indexed_sources(profile, guidelines)
    return route


@lru_cache(maxsize=1)
def load_guideline_routes_catalog() -> dict[str, Any]:
    profiles = _load_route_profiles()
    guidelines = _indexed_guidelines()
    routes = [_build_route(profile, guidelines) for profile in profiles]
    return {
        "catalog_version": 1,
        "routing_mode": "dynamic_profiles",
        "documentation": (
            "Condition routing profiles with indexed_sources resolved from the governed "
            "evidence index report and crawler seeds at load time."
        ),
        "profiles_path": str(PROFILES_PATH.relative_to(PROJECT_ROOT)),
        "routes": routes,
    }


def clear_guideline_routes_catalog_cache() -> None:
    load_guideline_routes_catalog.cache_clear()
