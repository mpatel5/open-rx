"""MME calculation interface — unavailable until governed CDC factors are ingested."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[5]
_PENDING = (
    _REPO
    / "data/knowledge_snapshots/snapshots/snap_2026_08_substance_evidence_v3"
    / "supporting/mme_conversion_factors_pending.json"
)


def load_mme_factor_registry() -> dict[str, Any]:
    if not _PENDING.exists():
        return {
            "status": "pending_source_intake",
            "conversion_factors": [],
            "dose_thresholds": [],
        }
    return json.loads(_PENDING.read_text())


def calculate_mme(
    *,
    medications: list[dict[str, Any]] | None = None,
    observation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return MME when governed conversion factors exist; otherwise unavailable.

    Never invents conversion factors or dose cutoffs.
    """
    del medications, observation  # reserved for future governed calculation
    registry = load_mme_factor_registry()
    factors = list(registry.get("conversion_factors") or [])
    if not factors:
        return {
            "status": "unavailable",
            "current_mme": None,
            "reason": "governed_mme_conversion_factors_not_authored",
            "blocked_on": list(registry.get("blocked_on") or []),
            "source_document_id": registry.get("source_document_id"),
            "factor_registry_status": registry.get("status"),
        }
    # Future: compute from governed factors only.
    return {
        "status": "unavailable",
        "current_mme": None,
        "reason": "mme_calculation_not_yet_implemented_for_authored_factors",
        "factor_registry_status": registry.get("status"),
    }
