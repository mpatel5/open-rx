"""Governed guideline catalog migration coverage registry (Phase 3.1d)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from backend.reference_db import load_guideline_optimizer_rules_catalog

MigrationStatus = Literal[
    "catalog_only",
    "candidate_available",
    "reviewed",
    "promoted",
    "shadow",
    "governed_authoritative",
    "catalog_retired",
]

ParityStatus = Literal[
    "not_started",
    "helpers_available",
    "passing",
    "failing",
]

MIGRATION_STATUSES = frozenset(
    {
        "catalog_only",
        "candidate_available",
        "reviewed",
        "promoted",
        "shadow",
        "governed_authoritative",
        "catalog_retired",
    }
)

PARITY_STATUSES = frozenset(
    {
        "not_started",
        "helpers_available",
        "passing",
        "failing",
    }
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_REGISTRY_PATH = _REPO_ROOT / "data" / "reference" / "guideline_migration" / "coverage_registry.json"


def load_migration_coverage_registry(path: Path | None = None) -> dict[str, Any]:
    registry_path = path or _REGISTRY_PATH
    return json.loads(registry_path.read_text(encoding="utf-8"))


def migration_rules(registry: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    payload = registry or load_migration_coverage_registry()
    return list(payload.get("rules") or [])


def migration_rule_index(registry: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    return {str(item["rule_id"]): item for item in migration_rules(registry)}


def migration_status_for_rule(rule_id: str, registry: dict[str, Any] | None = None) -> str | None:
    return migration_rule_index(registry).get(rule_id, {}).get("migration_status")


def catalog_skip_rule_ids(registry: dict[str, Any] | None = None) -> set[str]:
    """Catalog rules that must be skipped because governed runtime is authoritative."""
    skip: set[str] = set()
    for item in migration_rules(registry):
        if item.get("migration_status") != "governed_authoritative":
            continue
        if item.get("catalog_runtime_skipped_when_authoritative"):
            skip.add(str(item["rule_id"]))
    return skip


def governed_authoritative_rule_ids(registry: dict[str, Any] | None = None) -> set[str]:
    return {
        str(item["rule_id"])
        for item in migration_rules(registry)
        if item.get("migration_status") == "governed_authoritative"
    }


def parity_for_rule(rule_id: str, registry: dict[str, Any] | None = None) -> dict[str, Any] | None:
    return migration_rule_index(registry).get(rule_id, {}).get("parity")


def parity_passing_rule_ids(registry: dict[str, Any] | None = None) -> set[str]:
    passing: set[str] = set()
    for item in migration_rules(registry):
        parity = item.get("parity") or {}
        if parity.get("passed") is True and parity.get("status") == "passing":
            passing.add(str(item["rule_id"]))
    return passing


def migration_coverage_summary(registry: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = registry or load_migration_coverage_registry()
    rules = migration_rules(payload)
    by_status: dict[str, int] = {}
    by_domain: dict[str, int] = {}
    for item in rules:
        status = str(item.get("migration_status") or "unknown")
        domain = str(item.get("clinical_domain") or "unknown")
        by_status[status] = by_status.get(status, 0) + 1
        by_domain[domain] = by_domain.get(domain, 0) + 1
    return {
        "registry_version": payload.get("registry_version"),
        "rule_count": len(rules),
        "by_status": by_status,
        "by_domain": by_domain,
        "governed_authoritative_count": by_status.get("governed_authoritative", 0),
        "catalog_only_count": by_status.get("catalog_only", 0),
        "catalog_retired_count": by_status.get("catalog_retired", 0),
        "parity_passing_count": len(parity_passing_rule_ids(payload)),
        "recommended_next_domain": _recommended_next_domain(rules, payload),
    }


def _recommended_next_domain(rules: list[dict[str, Any]], registry: dict[str, Any]) -> str | None:
    order = list(registry.get("recommended_domain_order") or [])
    for domain in order:
        domain_rules = [item for item in rules if item.get("clinical_domain") == domain]
        if not domain_rules:
            continue
        if any(item.get("migration_status") == "governed_authoritative" for item in domain_rules):
            continue
        if any(item.get("migration_status") not in {"catalog_retired"} for item in domain_rules):
            return domain
    return None


def validate_migration_coverage_registry(registry: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    payload = registry or load_migration_coverage_registry()
    gaps: list[str] = []

    catalog = load_guideline_optimizer_rules_catalog()
    catalog_rule_ids = {
        str(rule.get("rule_id"))
        for rule in catalog.get("rules") or []
        if rule.get("rule_id")
    }
    registry_rules = migration_rules(payload)
    registry_rule_ids = {str(item.get("rule_id") or "") for item in registry_rules}

    if catalog_rule_ids != registry_rule_ids:
        missing = sorted(catalog_rule_ids - registry_rule_ids)
        extra = sorted(registry_rule_ids - catalog_rule_ids)
        if missing:
            gaps.append(f"missing_registry_rules:{missing}")
        if extra:
            gaps.append(f"unknown_registry_rules:{extra}")

    for item in registry_rules:
        rule_id = str(item.get("rule_id") or "")
        status = item.get("migration_status")
        if status not in MIGRATION_STATUSES:
            gaps.append(f"invalid_migration_status:{rule_id}:{status}")

        if status == "governed_authoritative" and not item.get("governed_criterion_id"):
            gaps.append(f"governed_authoritative_missing_criterion:{rule_id}")

        if status == "governed_authoritative" and not item.get("catalog_runtime_skipped_when_authoritative"):
            gaps.append(f"governed_authoritative_must_skip_catalog:{rule_id}")

        if status == "catalog_retired" and item.get("catalog_runtime_skipped_when_authoritative") is not True:
            gaps.append(f"catalog_retired_must_skip_catalog:{rule_id}")

        catalog_criterion_id = item.get("catalog_criterion_id")
        if catalog_criterion_id and not str(catalog_criterion_id).startswith("crit_guideline_"):
            gaps.append(f"invalid_catalog_criterion_id:{rule_id}")

        parity = item.get("parity")
        if not isinstance(parity, dict):
            gaps.append(f"missing_parity_metadata:{rule_id}")
        else:
            parity_status = parity.get("status")
            if parity_status not in PARITY_STATUSES:
                gaps.append(f"invalid_parity_status:{rule_id}:{parity_status}")
            if not isinstance(parity.get("passed"), bool):
                gaps.append(f"invalid_parity_passed:{rule_id}")
            last_verified = parity.get("lastVerified")
            if last_verified is not None and not isinstance(last_verified, str):
                gaps.append(f"invalid_parity_last_verified:{rule_id}")
            test_suite = parity.get("testSuite")
            if not isinstance(test_suite, list) or not all(isinstance(test, str) for test in test_suite):
                gaps.append(f"invalid_parity_test_suite:{rule_id}")
            if status == "governed_authoritative" and parity_status != "passing":
                gaps.append(f"governed_authoritative_requires_passing_parity:{rule_id}")
            if status == "governed_authoritative" and parity.get("passed") is not True:
                gaps.append(f"governed_authoritative_requires_parity_passed:{rule_id}")
            if status == "shadow" and parity_status not in {"helpers_available", "passing", "failing"}:
                gaps.append(f"shadow_requires_parity_progress:{rule_id}")

    authoritative = [item for item in registry_rules if item.get("migration_status") == "governed_authoritative"]
    if len(authoritative) != 1:
        gaps.append(f"expected_one_governed_authoritative_slice:found={len(authoritative)}")

    return not gaps, gaps
