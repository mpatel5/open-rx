"""Execute source-conflict resolution from the active clinical-policy snapshot."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.policy_loader import (
    active_clinical_policy_snapshot,
    source_conflict_policy,
    source_hierarchy,
)


def conflict_label() -> str | None:
    policy = active_clinical_policy_snapshot()
    if policy is None:
        return None
    return str(source_conflict_policy(policy).get("conflict_label") or "")


def hierarchy_rank(source_type: str) -> int | None:
    """Lower rank = higher authority per governed source_hierarchy."""
    policy = active_clinical_policy_snapshot()
    if policy is None:
        return None
    for row in source_hierarchy(policy):
        if row.get("source_type") == source_type:
            return int(row.get("rank") or 999)
    return None


def classify_source_agreement(
    evidence_positions: list[dict[str, Any]],
) -> tuple[str, str | None]:
    """
    Apply generic conflict policy — never silently prefer one source.

    Returns (sourceAgreement, conflictNote).
    """
    policy = active_clinical_policy_snapshot()
    if policy is None or len(evidence_positions) < 2:
        return "consistent", None

    conflict_cfg = source_conflict_policy(policy)
    if conflict_cfg.get("resolution") != "surface_conflict":
        return "consistent", None

    actions = {str(item.get("sourceAction") or item.get("action") or "").strip().lower()
               for item in evidence_positions}
    actions.discard("")
    if len(actions) <= 1:
        return "consistent", None

    label = conflict_cfg.get("conflict_label") or "Source conflict requiring clinician judgment"
    lines = []
    for item in evidence_positions:
        source_label = item.get("sourceTitle") or item.get("source_type") or "Source"
        action = item.get("sourceAction") or item.get("action") or ""
        if action:
            lines.append(f"{source_label}: {action}")
    note = f"{label}\n" + "\n".join(lines) if lines else label
    return "conflicting", note


def source_conflict_policy_version() -> str | None:
    policy = active_clinical_policy_snapshot()
    return policy.source_conflict_policy_version if policy else None
