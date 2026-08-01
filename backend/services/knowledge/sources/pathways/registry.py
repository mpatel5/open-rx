"""Generic intervention pathway registry."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.knowledge.sources.models import InterventionPathway

DEFAULT_PATHWAY_ROOT = PROJECT_ROOT / "knowledge" / "intervention_pathways"


class InterventionPathwayRegistry:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or DEFAULT_PATHWAY_ROOT

    def load(self, pathway_id: str) -> InterventionPathway | None:
        for record in self.load_all():
            if record.pathway_id == pathway_id:
                return record
        return None

    def load_all(self) -> list[InterventionPathway]:
        pathways_dir = self.root / "pathways"
        if not pathways_dir.is_dir():
            return []
        records: list[InterventionPathway] = []
        for path in sorted(pathways_dir.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            records.append(_pathway_from_dict(payload))
        return records


def _pathway_from_dict(payload: dict[str, Any]) -> InterventionPathway:
    return InterventionPathway(
        pathway_id=str(payload.get("pathway_id") or payload.get("id") or ""),
        version=str(payload.get("version") or ""),
        source_refs=list(payload.get("source_refs") or []),
        review_status=payload.get("review_status") or "needs_review",
        active=bool(payload.get("active")),
        entry_conditions=dict(payload.get("entry_conditions") or {}),
        steps=list(payload.get("steps") or []),
    )
