"""Governed reasoning graph evaluation for the Infer stage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.models.finding import Evidence, Finding
from backend.models.reasoning_graph import ReasoningEdge, ReasoningGraph, ReasoningNode

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_GRAPH = _REPO_ROOT / "data" / "knowledge_snapshots" / "infer_graphs" / "clinical_infer_v1.json"


def load_infer_graph(path: Path | None = None) -> dict[str, Any]:
    graph_path = path or _DEFAULT_GRAPH
    return json.loads(graph_path.read_text())


def evaluate_infer_graph(
    *,
    findings: list[Finding],
    patient_facts: dict[str, Any],
    medications: list[dict[str, Any]],
    graph: dict[str, Any] | None = None,
) -> tuple[list[Finding], ReasoningGraph]:
    graph = graph or load_infer_graph()
    nodes: list[ReasoningNode] = []
    edges: list[ReasoningEdge] = []
    inferred: list[Finding] = []

    for finding in findings:
        nodes.append(
            ReasoningNode(
                id=f"finding:{finding.resolved_finding_id()}",
                kind="finding",
                ref_id=finding.resolved_finding_id(),
                label=finding.headline_value(),
            )
        )

    for pattern in graph.get("patterns") or []:
        if not isinstance(pattern, dict):
            continue
        if not _pattern_matches(pattern, findings=findings, patient_facts=patient_facts, medications=medications):
            continue
        inferred_finding = _emit_inferred_finding(pattern)
        inferred.append(inferred_finding)
        pattern_id = str(pattern.get("id") or "infer_pattern")
        nodes.append(
            ReasoningNode(
                id=f"inferred:{pattern_id}",
                kind="inferred",
                ref_id=pattern_id,
                label=inferred_finding.headline_value(),
            )
        )
        for finding in findings:
            if _pattern_uses_finding(pattern, finding):
                edges.append(
                    ReasoningEdge(
                        source=f"finding:{finding.resolved_finding_id()}",
                        target=f"inferred:{pattern_id}",
                        relation="combines_with",
                    )
                )

    reasoning_graph = ReasoningGraph.build(nodes=nodes, edges=edges)
    return findings + inferred, reasoning_graph


def _pattern_matches(
    pattern: dict[str, Any],
    *,
    findings: list[Finding],
    patient_facts: dict[str, Any],
    medications: list[dict[str, Any]],
) -> bool:
    kind = pattern.get("kind")
    if kind == "medication_token_count":
        return _medication_token_count(medications, pattern) >= int(pattern.get("min_count") or 0)
    if kind == "patient_medication_finding_combo":
        return _aki_risk_combo(pattern, findings=findings, patient_facts=patient_facts, medications=medications)
    if kind == "finding_category":
        categories = {str(item).lower() for item in pattern.get("categories") or []}
        return any(finding.category.lower() in categories for finding in findings)
    return False


def _pattern_uses_finding(pattern: dict[str, Any], finding: Finding) -> bool:
    if pattern.get("kind") == "finding_category":
        categories = {str(item).lower() for item in pattern.get("categories") or []}
        return finding.category.lower() in categories
    if pattern.get("kind") == "patient_medication_finding_combo":
        return finding.category in {"interaction", "contraindication", "renal_dose"}
    return False


def _medication_token_count(medications: list[dict[str, Any]], pattern: dict[str, Any]) -> int:
    tokens = [str(token).lower() for token in pattern.get("tokens") or []]
    count = 0
    for med in medications:
        blob = " ".join(
            [
                str(med.get("generic_name") or ""),
                str(med.get("raw_name") or ""),
                " ".join(str(item) for item in (med.get("related_concepts") or [])),
            ]
        ).lower()
        if any(token in blob for token in tokens):
            count += 1
    return count


def _aki_risk_combo(
    pattern: dict[str, Any],
    *,
    findings: list[Finding],
    patient_facts: dict[str, Any],
    medications: list[dict[str, Any]],
) -> bool:
    condition_blob = " ".join(str(item) for item in patient_facts.get("conditions") or []).lower()
    condition_tokens = [str(token).lower() for token in pattern.get("patient_condition_tokens") or []]
    if not any(token in condition_blob for token in condition_tokens):
        return False

    groups = pattern.get("required_medication_groups") or []
    med_blob = " ".join(
        str(med.get("generic_name") or med.get("raw_name") or "") for med in medications
    ).lower()
    for group in groups:
        if not any(str(token).lower() in med_blob for token in group):
            return False

    if not findings:
        return True
    return any(finding.category in {"interaction", "contraindication", "renal_dose"} for finding in findings)


def _emit_inferred_finding(pattern: dict[str, Any]) -> Finding:
    emit = dict(pattern.get("emit") or {})
    extra = {"infer_pattern_id": pattern.get("id"), "engine": "clinical_intelligence_infer"}
    if emit.get("triggers_alternative_engine"):
        extra["triggers_alternative_engine"] = True
    evidence_cfg = dict(emit.get("evidence") or {})
    source = str(
        evidence_cfg.get("source")
        or emit.get("evidence_source")
        or "FDA Drug Safety Communication"
    )
    reference_url = str(
        evidence_cfg.get("reference_url")
        or emit.get("reference_url")
        or "https://www.fda.gov/drugs/drug-safety-and-availability/fda-drug-safety-communication-fda-warns-about-serious-risks-and-death-when-combining-opioid-pain-or"
    )
    citation = str(
        evidence_cfg.get("citation")
        or emit.get("rationale")
        or "Concurrent CNS depressants increase serious sedation and fall risk."
    )
    return Finding(
        category=str(emit.get("category") or "guideline_optimization"),
        severity=str(emit.get("severity") or "moderate"),
        recommendation=str(emit.get("recommendation") or ""),
        rationale=str(emit.get("rationale") or ""),
        confidence=str(emit.get("confidence") or "moderate"),
        finding_id=str(emit.get("finding_id") or pattern.get("id")),
        headline=str(emit.get("headline") or "Inferred clinical conclusion"),
        engine="clinical_intelligence_infer",
        evidence=[
            Evidence(
                source=source,
                source_type=str(evidence_cfg.get("source_type") or "guideline"),
                reference_url=reference_url,
                citation=citation,
                confidence=str(emit.get("confidence") or "moderate"),
            )
        ],
        extra=extra,
    )
