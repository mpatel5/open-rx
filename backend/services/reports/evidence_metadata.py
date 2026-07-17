"""
OpenRx Module: Clinical Finding Evidence Metadata

Every catalog finding must carry traceable evidence:
  source, source_type, reference_url, citation or evidence_excerpt,
  confidence, and last_updated or retrieved_at.

Curated JSON rules inherit catalog evidence_defaults; rule-level fields override.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from backend.services.reports.clinical_text import truncate_excerpt

EVIDENCE_FIELDS = (
    "source",
    "source_type",
    "reference_url",
    "citation",
    "evidence_excerpt",
    "evidence_level",
    "last_reviewed",
    "last_updated",
    "retrieved_at",
    "confidence",
)

ALLOWED_SOURCE_TYPES = frozenset({
    "label",
    "retrieved",
    "curated",
    "guideline",
    "consensus",
    "calculator",
})

ALLOWED_EVIDENCE_LEVELS = frozenset({
    "label",
    "guideline",
    "consensus",
    "retrieved",
})

ALLOWED_CONFIDENCE = frozenset({"high", "moderate", "low"})

EVIDENCE_HIERARCHY = (
    {"tier": "FDA labeling", "weight": 5, "weight_label": "Very strong"},
    {"tier": "Society guideline", "weight": 5, "weight_label": "Very strong"},
    {"tier": "Clinical reference", "weight": 4, "weight_label": "Strong"},
    {"tier": "Reference-validated rule", "weight": 4, "weight_label": "Strong"},
    {"tier": "Systematic review", "weight": 4, "weight_label": "Strong"},
    {"tier": "RCT", "weight": 4, "weight_label": "Strong"},
    {"tier": "OpenRx structured clinical rule", "weight": 3, "weight_label": "Moderate"},
    {"tier": "Observational", "weight": 3, "weight_label": "Moderate"},
    {"tier": "Expert opinion", "weight": 2, "weight_label": "Low"},
    {"tier": "Internal heuristic", "weight": 2, "weight_label": "Internal"},
    {"tier": "Curated rule", "weight": 3, "weight_label": "Moderate"},
)

_EVIDENCE_TIER_ALIASES = {
    "label": "FDA labeling",
    "fda labeling": "FDA labeling",
    "guideline": "Society guideline",
    "society guideline": "Society guideline",
    "consensus": "Society guideline",
    "clinical reference": "Clinical reference",
    "clinicalkey": "Clinical reference",
    "class overview": "Clinical reference",
    "reference-validated rule": "Reference-validated rule",
    "lexicomp-validated": "Reference-validated rule",
    "curated": "OpenRx structured clinical rule",
    "openrx clinical rule": "OpenRx structured clinical rule",
    "openrx structured clinical rule": "OpenRx structured clinical rule",
    "retrieved": "Observational",
}


def evidence_hierarchy_label(tier: str | None, *, source_type: str | None = None) -> dict:
    normalized = (tier or source_type or "Curated rule").strip().lower()
    normalized = _EVIDENCE_TIER_ALIASES.get(normalized, tier or "Curated rule")
    for entry in EVIDENCE_HIERARCHY:
        if entry["tier"].lower() == str(normalized).lower():
            return dict(entry)
    return {"tier": tier or "Curated rule", "weight": 2, "weight_label": "Internal"}

RULE_EVIDENCE_KEYS = frozenset({
    "source",
    "reference_url",
    "citation",
    "last_reviewed",
    "evidence_level",
})


class EvidenceValidationError(ValueError):
    """Raised when a clinical finding lacks required evidence metadata."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def infer_source_type(
    finding: dict,
    metadata: dict | None = None,
) -> str:
    metadata = metadata or {}
    explicit = metadata.get("source_type") or finding.get("source_type")
    if explicit in ALLOWED_SOURCE_TYPES:
        return explicit

    match_type = (finding.get("match_type") or "").lower()
    if match_type in {"lactmed_record", "mothertobaby_record", "guideline_rag"}:
        return "retrieved"
    if match_type in {"deprescribing_rule", "guideline_optimizer_rule"}:
        return "guideline"

    source = (metadata.get("source") or finding.get("source") or "").lower()
    if "dailymed" in source or "fda label" in source or "openfda" in source:
        return "label"
    if "lactmed" in source or "mothertobaby" in source:
        return "retrieved"
    if "cpic" in source:
        return "guideline"
    if "beers" in source or "stopp" in source or "start" in source:
        return "guideline"
    if "catalog" in source or "curated" in source:
        return "curated"
    if finding.get("match_type") == "curated_rule":
        return "curated"
    return "curated"


def infer_confidence(metadata: dict) -> str:
    explicit = metadata.get("confidence")
    if explicit in ALLOWED_CONFIDENCE:
        return explicit

    source_type = metadata.get("source_type")
    has_url = bool(metadata.get("reference_url"))
    has_excerpt = bool(metadata.get("evidence_excerpt"))
    has_citation = bool(metadata.get("citation"))

    if source_type == "retrieved" and has_url:
        return "high"
    if source_type == "label" and has_url and (has_excerpt or has_citation):
        return "high"
    if source_type == "guideline" and has_url and has_citation:
        return "moderate"
    if source_type == "curated" and has_url and has_citation:
        return "moderate"
    if has_url and (has_excerpt or has_citation):
        return "moderate"
    return "low"


def resolve_rule_evidence(rule: dict, catalog: dict) -> dict:
    """Merge catalog evidence_defaults with rule-level evidence fields."""
    defaults = catalog.get("evidence_defaults") or {}
    merged = dict(defaults)
    for key in RULE_EVIDENCE_KEYS:
        value = rule.get(key)
        if value:
            merged[key] = value
    if rule.get("guideline") and not merged.get("source"):
        merged["source"] = rule["guideline"]
    if rule.get("source") and not merged.get("source"):
        merged["source"] = rule["source"]
    if not merged.get("citation") and rule.get("reason"):
        merged["citation"] = rule["reason"]
    elif not merged.get("citation") and rule.get("recommendation"):
        merged["citation"] = rule["recommendation"]
    if rule.get("reference_url") and not merged.get("reference_url"):
        merged["reference_url"] = rule["reference_url"]
    return merged


def evidence_list_from_rule(rule: dict, catalog: dict) -> list[dict]:
    resolved = resolve_rule_evidence(rule, catalog)
    if not resolved:
        return []
    return [{
        "source": resolved.get("source"),
        "type": "curated_rule",
        "rule_id": rule.get("rule_id"),
        "reference_url": resolved.get("reference_url"),
        "citation": resolved.get("citation"),
        "evidence_level": resolved.get("evidence_level"),
        "last_reviewed": resolved.get("last_reviewed"),
    }]


def attach_rule_evidence_to_finding(finding: dict, rule: dict, catalog: dict) -> dict:
    """Attach curated rule evidence metadata and structured evidence[] to a finding."""
    resolved = resolve_rule_evidence(rule, catalog)
    evidence_items = evidence_list_from_rule(rule, catalog)
    if evidence_items:
        finding["evidence"] = evidence_items
    if resolved.get("reference_url"):
        finding["reference_url"] = resolved["reference_url"]
    if resolved.get("source"):
        finding["source"] = resolved["source"]
    finding["evidence_metadata"] = build_evidence_metadata(finding, resolved)
    return finding


def _normalize_evidence_list(evidence: Any) -> list[dict]:
    """Accept legacy single-dict or list evidence shapes."""
    if not evidence:
        return []
    if isinstance(evidence, dict):
        return [evidence]
    if isinstance(evidence, list):
        return [item for item in evidence if isinstance(item, dict)]
    return []


def _evidence_text(item: dict) -> str | None:
    for key in ("citation", "evidence_excerpt", "excerpt_display", "excerpt", "text", "recommendation_hint"):
        value = item.get(key)
        if value:
            return truncate_excerpt(str(value))
    return None


def _evidence_reference_url(item: dict) -> str | None:
    for key in ("reference_url", "source_url", "document_url", "url"):
        value = item.get(key)
        if value:
            return str(value)
    return None


def _first_reference_url(finding: dict) -> str | None:
    if finding.get("reference_url"):
        return finding["reference_url"]
    for item in _normalize_evidence_list(finding.get("evidence")):
        url = _evidence_reference_url(item)
        if url:
            return url
    lactmed = finding.get("lactmed") or {}
    if lactmed.get("reference_url"):
        return lactmed["reference_url"]
    if lactmed.get("database_url"):
        return lactmed["database_url"]
    mothertobaby = finding.get("mothertobaby") or {}
    if mothertobaby.get("reference_url"):
        return mothertobaby["reference_url"]
    if mothertobaby.get("database_url"):
        return mothertobaby["database_url"]
    return None


def _first_excerpt(finding: dict) -> str | None:
    metadata = finding.get("evidence_metadata") or {}
    if metadata.get("evidence_excerpt"):
        return metadata["evidence_excerpt"]
    if finding.get("label_excerpt"):
        return truncate_excerpt(finding["label_excerpt"])
    if finding.get("how_to_adjust"):
        return truncate_excerpt(finding["how_to_adjust"])
    if finding.get("recommendation"):
        return truncate_excerpt(finding["recommendation"])
    excerpts = finding.get("excerpt_display") or []
    if excerpts:
        return excerpts[0]
    recommendation = finding.get("recommendation") or ""
    if recommendation and finding.get("match_type") in {
        "lactmed_record",
        "mothertobaby_record",
        "guideline_rag",
        "label_lactation",
        "label_contraindication",
    }:
        return truncate_excerpt(recommendation)
    for item in _normalize_evidence_list(finding.get("evidence")):
        excerpt = _evidence_text(item)
        if excerpt:
            return excerpt
    return None


def build_evidence_metadata(
    finding: dict,
    resolved_rule: dict | None = None,
) -> dict:
    """Build normalized evidence_metadata from a finding and optional curated rule fields."""
    existing = dict(finding.get("evidence_metadata") or {})
    if resolved_rule:
        existing = {**existing, **{k: v for k, v in resolved_rule.items() if v}}

    evidence_list = _normalize_evidence_list(finding.get("evidence"))
    if evidence_list:
        first = evidence_list[0]
        existing.setdefault("source", first.get("source") or first.get("document_title"))
        existing.setdefault("reference_url", _evidence_reference_url(first))
        existing.setdefault("citation", _evidence_text(first))
        existing.setdefault("evidence_level", first.get("evidence_level"))
        if first.get("last_reviewed"):
            existing.setdefault("last_reviewed", first["last_reviewed"])
            existing.setdefault("last_updated", first["last_reviewed"])

    existing.setdefault("source", finding.get("source"))
    existing.setdefault("reference_url", _first_reference_url(finding))
    existing.setdefault("evidence_excerpt", _first_excerpt(finding))

    if finding.get("match_type") == "lactmed_record":
        existing.setdefault("source", "Drugs and Lactation Database (LactMed®)")
        existing.setdefault("source_type", "retrieved")
        existing.setdefault("evidence_level", "retrieved")
        lactmed = finding.get("lactmed") or {}
        existing.setdefault("last_updated", lactmed.get("last_revision"))
    elif finding.get("match_type") == "mothertobaby_record":
        existing.setdefault("source", "MotherToBaby")
        existing.setdefault("source_type", "retrieved")
        existing.setdefault("evidence_level", "retrieved")
        mothertobaby = finding.get("mothertobaby") or {}
        existing.setdefault("last_updated", mothertobaby.get("last_modified"))
    elif finding.get("match_type") == "guideline_rag":
        existing.setdefault("source_type", "retrieved")
        existing.setdefault("evidence_level", "retrieved")

    existing.setdefault("source_type", infer_source_type(finding, existing))
    existing.setdefault("confidence", infer_confidence(existing))

    if existing.get("last_reviewed") and not existing.get("last_updated"):
        existing["last_updated"] = existing["last_reviewed"]
    if not existing.get("last_updated") and not existing.get("retrieved_at"):
        if existing.get("source_type") == "retrieved":
            existing["retrieved_at"] = utc_now_iso()
        else:
            existing["retrieved_at"] = utc_now_iso()

    return {key: existing[key] for key in EVIDENCE_FIELDS if existing.get(key) is not None}


def validate_evidence_metadata(metadata: dict, *, finding_id: str | None = None) -> list[str]:
    prefix = f"{finding_id}: " if finding_id else ""
    errors: list[str] = []

    if not metadata.get("source"):
        errors.append(f"{prefix}missing source")
    source_type = metadata.get("source_type")
    if source_type not in ALLOWED_SOURCE_TYPES:
        errors.append(f"{prefix}invalid or missing source_type")
    reference_url = metadata.get("reference_url")
    if not reference_url or not str(reference_url).startswith("http"):
        errors.append(f"{prefix}missing reference_url")
    if not metadata.get("evidence_excerpt") and not metadata.get("citation"):
        errors.append(f"{prefix}missing evidence_excerpt or citation")
    if metadata.get("confidence") not in ALLOWED_CONFIDENCE:
        errors.append(f"{prefix}missing or invalid confidence")
    if not metadata.get("last_updated") and not metadata.get("retrieved_at"):
        errors.append(f"{prefix}missing last_updated or retrieved_at")
    evidence_level = metadata.get("evidence_level")
    if evidence_level and evidence_level not in ALLOWED_EVIDENCE_LEVELS:
        errors.append(f"{prefix}invalid evidence_level")

    return errors


def validate_finding_entry(entry: dict) -> list[str]:
    finding_id = entry.get("finding_id") or entry.get("issue_id") or "unknown"
    metadata = entry.get("evidence_metadata") or build_evidence_metadata(entry)
    return validate_evidence_metadata(metadata, finding_id=finding_id)


def validate_findings_catalog(
    catalog: dict[str, dict],
    *,
    strict: bool = True,
) -> list[str]:
    errors: list[str] = []
    for finding_id, entry in catalog.items():
        errors.extend(validate_finding_entry({**entry, "finding_id": finding_id}))
    if strict and errors:
        raise EvidenceValidationError("; ".join(errors))
    return errors


def validate_curated_catalog_rules(catalog: dict) -> list[str]:
    """Ensure every curated rule resolves to complete evidence after defaults merge."""
    errors: list[str] = []
    defaults = catalog.get("evidence_defaults") or {}
    for rule in catalog.get("rules") or []:
        rule_id = rule.get("rule_id") or "unknown"
        merged = resolve_rule_evidence(rule, catalog)
        metadata = build_evidence_metadata({"evidence_metadata": merged, "source": merged.get("source")})
        errors.extend(validate_evidence_metadata(metadata, finding_id=rule_id))
        if not defaults and not any(rule.get(key) for key in RULE_EVIDENCE_KEYS):
            errors.append(f"{rule_id}: rule has no evidence fields and catalog has no evidence_defaults")
    return errors


def enrich_catalog_entry(entry: dict) -> dict:
    """Normalize a catalog entry and attach evidence_metadata."""
    enriched = dict(entry)
    enriched["evidence_metadata"] = build_evidence_metadata(enriched)
    if enriched["evidence_metadata"].get("reference_url") and not enriched.get("reference_url"):
        enriched["reference_url"] = enriched["evidence_metadata"]["reference_url"]
    return enriched
