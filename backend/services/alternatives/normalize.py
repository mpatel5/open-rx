"""Normalize alternative candidates to RxNorm identities."""

from __future__ import annotations

from typing import Any


def normalize_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for candidate in candidates:
        name = str(candidate.get("name") or "").strip()
        if not name:
            continue
        normalized.append(
            {
                **candidate,
                "normalized_name": name.lower(),
                "rxcui": candidate.get("rxcui"),
            }
        )
    return normalized
