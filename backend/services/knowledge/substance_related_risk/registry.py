"""Load active substance_related_risk criteria from a governed snapshot."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot

SUBSTANCE_RISK_FAMILY = "substance_related_risk"


def _parallel_staging_mode() -> bool:
    return os.environ.get("OPENRX_GOVERNED_PARALLEL", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _lifecycle_allowed(raw: dict[str, Any]) -> bool:
    status = str(raw.get("lifecycleStatus") or raw.get("status") or "").strip()
    if status == "active":
        return True
    if _parallel_staging_mode() and status == "technically_validated":
        return True
    return False


def _staging_report_lifecycle_allowed(raw: dict[str, Any]) -> bool:
    status = str(raw.get("lifecycleStatus") or raw.get("status") or "").strip()
    return status in {"active", "technically_validated", "candidate"}


def _criterion_family(raw: dict[str, Any]) -> str:
    return str(raw.get("family") or raw.get("finding_family") or "").strip()


@dataclass(frozen=True)
class SubstanceRiskRegistry:
    snapshot: KnowledgeSnapshot
    criteria: tuple[dict[str, Any], ...]
    entity_groups: tuple[dict[str, Any], ...]
    recommendations: tuple[dict[str, Any], ...]
    evidence: tuple[dict[str, Any], ...]
    screening_instruments: tuple[dict[str, Any], ...]
    test_cases: tuple[dict[str, Any], ...]

    @classmethod
    def from_snapshot(cls, snapshot: KnowledgeSnapshot | None) -> SubstanceRiskRegistry | None:
        if snapshot is None:
            return None
        criteria = tuple(
            raw
            for raw in snapshot.criteria
            if _criterion_family(raw) == SUBSTANCE_RISK_FAMILY and _lifecycle_allowed(raw)
        )
        return cls._build(snapshot, criteria)

    @classmethod
    def from_snapshot_for_staging_report(
        cls,
        snapshot: KnowledgeSnapshot | None,
    ) -> SubstanceRiskRegistry | None:
        if snapshot is None:
            return None
        criteria = tuple(
            raw
            for raw in snapshot.criteria
            if _criterion_family(raw) == SUBSTANCE_RISK_FAMILY and _staging_report_lifecycle_allowed(raw)
        )
        return cls._build(snapshot, criteria)

    @classmethod
    def _build(
        cls,
        snapshot: KnowledgeSnapshot,
        criteria: tuple[dict[str, Any], ...],
    ) -> SubstanceRiskRegistry:
        return cls(
            snapshot=snapshot,
            criteria=criteria,
            entity_groups=snapshot.entity_groups,
            recommendations=snapshot.recommendations,
            evidence=snapshot.evidence,
            screening_instruments=snapshot.screening_instruments,
            test_cases=snapshot.test_cases,
        )

    def active_criteria(self, *, family: str = SUBSTANCE_RISK_FAMILY) -> list[dict[str, Any]]:
        if family != SUBSTANCE_RISK_FAMILY:
            return []
        return list(self.criteria)

    def recommendation_by_id(self, recommendation_id: str) -> dict[str, Any] | None:
        for record in self.recommendations:
            record_id = str(record.get("recommendation_id") or record.get("id") or "")
            if record_id == recommendation_id:
                return record
        return None

    def evidence_by_id(self, evidence_id: str) -> dict[str, Any] | None:
        for record in self.evidence:
            if str(record.get("id") or "") == evidence_id:
                return record
        return None


def active_substance_risk_criteria(
    snapshot: KnowledgeSnapshot | None = None,
) -> list[dict[str, Any]]:
    snapshot = snapshot or active_knowledge_snapshot()
    registry = SubstanceRiskRegistry.from_snapshot(snapshot)
    if registry is None:
        return []
    return registry.active_criteria()


def staging_report_registry(
    snapshot: KnowledgeSnapshot | None,
) -> SubstanceRiskRegistry | None:
    return SubstanceRiskRegistry.from_snapshot_for_staging_report(snapshot)
