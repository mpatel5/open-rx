"""Resolve governed patient education resources — display only, not detection."""

from __future__ import annotations

from typing import Any

from backend.services.evidence.medlineplus import ATTRIBUTION, fetch_medlineplus_health_topic
from backend.services.knowledge.snapshot import KnowledgeSnapshot

DEFAULT_SECTION_LABEL = "Learn about medicine safety"
DEFAULT_VIEW_RESOURCES_LABEL = "View trusted resources"
DEFAULT_READ_LABEL = "Read trusted resource"


def collect_patient_education_concepts(
    finding_entries: list[dict[str, Any]],
    *,
    snapshot: KnowledgeSnapshot | None = None,
) -> list[str]:
    """Collect governed education concepts from findings — never from MedlinePlus."""
    concepts: list[str] = []
    seen: set[str] = set()

    criterion_by_id: dict[str, dict[str, Any]] = {}
    if snapshot is not None:
        for criterion in snapshot.criteria:
            criterion_id = str(criterion.get("criterion_id") or criterion.get("id") or "")
            if criterion_id:
                criterion_by_id[criterion_id] = criterion

    for entry in finding_entries:
        extra = dict(entry.get("extra") or {})
        for concept in extra.get("patient_education_concepts") or []:
            normalized = str(concept or "").strip().lower()
            if normalized and normalized not in seen:
                seen.add(normalized)
                concepts.append(normalized)

        criterion_id = str(
            extra.get("structured_criterion_id")
            or entry.get("finding_id")
            or ""
        )
        criterion = criterion_by_id.get(criterion_id) or {}
        for concept in criterion.get("patient_education_concepts") or []:
            normalized = str(concept or "").strip().lower()
            if normalized and normalized not in seen:
                seen.add(normalized)
                concepts.append(normalized)

    return concepts


def _resource_matches_concepts(resource: dict[str, Any], concepts: list[str]) -> bool:
    if not concepts:
        return False
    if resource.get("active") is False:
        return False
    applicable = {
        str(concept or "").strip().lower()
        for concept in (resource.get("applicable_concepts") or [])
        if str(concept or "").strip()
    }
    if not applicable:
        return False
    return bool(applicable.intersection(concepts))


def enrich_patient_education_resource(resource: dict[str, Any]) -> dict[str, Any]:
    """Optionally sync MedlinePlus topic metadata into a governed resource record."""
    if str(resource.get("source_method") or "") != "medlineplus_api":
        return dict(resource)

    topic_url = str(resource.get("topic_url") or "")
    synced = fetch_medlineplus_health_topic(topic_url)
    enriched = dict(resource)
    if synced:
        if synced.get("title") and not enriched.get("title"):
            enriched["title"] = synced["title"]
        if synced.get("learn_topics") and not enriched.get("learn_topics"):
            enriched["learn_topics"] = list(synced["learn_topics"])
        enriched["topic_url"] = synced.get("topic_url") or topic_url
        enriched["source_synced"] = True
    enriched.setdefault("publisher_attribution", ATTRIBUTION)
    return enriched


def serialize_patient_education_resource(resource: dict[str, Any]) -> dict[str, Any]:
    return {
        "resource_id": resource.get("resource_id"),
        "resource_type": resource.get("resource_type") or "patient_education",
        "publisher": resource.get("publisher") or "MedlinePlus",
        "publisher_attribution": resource.get("publisher_attribution") or ATTRIBUTION,
        "title": resource.get("title"),
        "topic_url": resource.get("topic_url"),
        "audience": resource.get("audience") or "patient",
        "learn_topics": list(resource.get("learn_topics") or []),
        "applicable_concepts": list(resource.get("applicable_concepts") or []),
        "source_method": resource.get("source_method"),
        "read_label": resource.get("read_label") or DEFAULT_READ_LABEL,
        "active": bool(resource.get("active", True)),
    }


def resolve_patient_education_resources(
    *,
    snapshot: KnowledgeSnapshot | None,
    concepts: list[str],
    enrich: bool = True,
) -> list[dict[str, Any]]:
    """Return governed patient education cards for the supplied concepts."""
    if snapshot is None or not concepts:
        return []

    resources = list(getattr(snapshot, "patient_education_resources", ()) or ())
    matched: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for resource in resources:
        if not _resource_matches_concepts(resource, concepts):
            continue
        resource_id = str(resource.get("resource_id") or "")
        if resource_id and resource_id in seen_ids:
            continue
        if resource_id:
            seen_ids.add(resource_id)
        payload = enrich_patient_education_resource(resource) if enrich else dict(resource)
        matched.append(serialize_patient_education_resource(payload))
    return matched


def patient_education_section_payload(resources: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not resources:
        return None
    return {
        "section_label": DEFAULT_SECTION_LABEL,
        "view_resources_label": DEFAULT_VIEW_RESOURCES_LABEL,
        "resources": resources,
    }
