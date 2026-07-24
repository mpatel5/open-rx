"""Execute source-backed severity mapping from the active clinical-policy snapshot."""

from __future__ import annotations

from backend.models.clinical_contract import ClinicalSeverity
from backend.services.knowledge.policy_loader import (
    active_clinical_policy_snapshot,
    compiled_severity_patterns,
    default_severity,
    legacy_severity_map,
)


def map_source_strength_to_severity(
    source_strength: str | None,
    *,
    fallback_severity: str | None = None,
    source_language: str | None = None,
) -> ClinicalSeverity | None:
    """
    Map a criterion's sourceStrength or source prose to high/medium/low.

    Policy: severity derives from documented source language through the active
    versioned clinical-policy snapshot — not from per-drug code or config files.
    """
    policy = active_clinical_policy_snapshot()
    if policy is None:
        return None

    patterns = compiled_severity_patterns(policy)
    for text in (source_strength, source_language):
        if not text:
            continue
        for pattern, severity in patterns:
            if pattern.search(text):
                return severity

    if source_strength:
        mapped = legacy_severity_map(policy).get(str(source_strength).lower())
        if mapped:
            return mapped

    if fallback_severity:
        mapped = legacy_severity_map(policy).get(str(fallback_severity).lower())
        if mapped:
            return mapped

    return default_severity(policy)


def severity_policy_version() -> str | None:
    policy = active_clinical_policy_snapshot()
    return policy.severity_policy_version if policy else None
