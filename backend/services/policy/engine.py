"""Policy Engine — severity, ranking, confidence, and conflict resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.findings.ranking import rank_findings
from backend.services.knowledge.policy_loader import active_clinical_policy_snapshot


@dataclass(frozen=True)
class PolicyResult:
    findings: list[Finding]
    policy_snapshot_id: str | None = None
    ranking_policy_version: str | None = None
    severity_policy_version: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class PolicyEngine:
    """
    Applies governed presentation policy to clinical findings.

    Policy consumes findings only — it never reads source documents or patient facts.
    """

    def apply(self, findings: list[Finding]) -> PolicyResult:
        policy = active_clinical_policy_snapshot()
        ranked = rank_findings(list(findings))
        annotated = [self._attach_policy_metadata(finding, policy) for finding in ranked]
        return PolicyResult(
            findings=annotated,
            policy_snapshot_id=policy.policy_snapshot_id if policy else None,
            ranking_policy_version=policy.ranking_policy_version if policy else None,
            severity_policy_version=policy.severity_policy_version if policy else None,
        )

    def _attach_policy_metadata(self, finding: Finding, policy: Any) -> Finding:
        extra = dict(finding.extra or {})
        explanation = FindingExplanation.from_extra(extra) or FindingExplanation(
            why=finding.headline or finding.category,
            knowledge_record_ids=tuple(extra.get("knowledge_record_ids") or ()),
            reasoning_steps=tuple(extra.get("reasoning_steps") or ()),
        )
        policy_id = policy.policy_snapshot_id if policy else None
        enriched = FindingExplanation(
            why=explanation.why,
            knowledge_record_ids=explanation.knowledge_record_ids,
            reasoning_graph_id=explanation.reasoning_graph_id,
            policy_snapshot_id=policy_id,
            reasoning_steps=explanation.reasoning_steps,
        )
        extra.update(enriched.to_extra())
        finding.extra = extra
        return finding
