"""Resolve knowledge for the current patient and regimen."""

from __future__ import annotations

from typing import Any

from backend.models.knowledge_record import KnowledgeBundle
from backend.services.knowledge.layer import KnowledgeLayer
from backend.services.knowledge.query import KnowledgeQuery


def resolve_knowledge(
    *,
    medications: list[dict[str, Any]],
    label_sections_cache: dict[str, Any],
    aspects: tuple[str, ...] = ("identity", "contraindications", "interactions", "pregnancy"),
) -> list[KnowledgeBundle]:
    """
    Fetch immutable knowledge records for the regimen.

    Read-only: no reasoning or policy decisions occur here.
    """
    layer = KnowledgeLayer()
    bundles: list[KnowledgeBundle] = []
    for med in medications:
        if med.get("status") != "found":
            continue
        name = (med.get("generic_name") or med.get("raw_name") or "").strip()
        if not name:
            continue
        cache_key = name.lower()
        label_sections = label_sections_cache.get(cache_key) or {}
        bundles.append(
            layer.query(
                KnowledgeQuery(
                    subject=name,
                    aspects=aspects,
                    context={
                        "medication": med,
                        "label_sections": label_sections,
                        "setid": (label_sections.get("_setid") if isinstance(label_sections, dict) else None),
                    },
                    source_filter=("rxnorm", "dailymed"),
                )
            )
        )
    return bundles
