"""Build reviewable guideline criterion candidates without snapshot promotion (Phase 3.1b)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.models.guideline_criterion_candidate import GuidelineCriterionCandidate
from backend.services.knowledge.guideline_candidate_extractor import (
    extract_recommendation_candidates_from_corpus,
)
from backend.services.knowledge.guideline_candidate_normalizer import (
    deduplicate_candidates,
    normalize_extracted_candidates,
)
from backend.services.knowledge.guideline_candidate_validation import validate_candidate_artifact

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_CANDIDATE_ROOT = _REPO_ROOT / "data" / "knowledge_candidates"


def build_guideline_criterion_candidates(
    *,
    corpus_path: Path,
    section_keys: tuple[str, ...] | None = None,
) -> list[GuidelineCriterionCandidate]:
    """
    sections.json → extraction → normalization → contract validation → candidate artifact.

    Stops before knowledge snapshot promotion or activation.
    """
    document, extracted = extract_recommendation_candidates_from_corpus(
        corpus_path=corpus_path,
        section_keys=section_keys,
    )
    candidates = normalize_extracted_candidates(document=document, extracted_candidates=extracted)
    validated = [validate_candidate_artifact(candidate) for candidate in candidates]
    return deduplicate_candidates(validated)


def write_guideline_criterion_candidates(
    candidates: list[GuidelineCriterionCandidate],
    *,
    output_root: Path | None = None,
    guideline_id: str | None = None,
) -> Path:
    """Persist candidate artifacts for human review. Does not touch knowledge snapshots."""
    if not candidates:
        raise ValueError("no_candidates_to_write")

    resolved_guideline_id = guideline_id or candidates[0].guideline_id
    root = output_root or _DEFAULT_CANDIDATE_ROOT
    package_root = root / resolved_guideline_id
    candidates_dir = package_root / "candidates"
    candidates_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "guideline_id": resolved_guideline_id,
        "candidate_count": len(candidates),
        "promoted": False,
        "candidates": [candidate.candidate_id for candidate in candidates],
    }
    (package_root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for candidate in candidates:
        path = candidates_dir / f"{candidate.candidate_id}.json"
        path.write_text(json.dumps(candidate.to_dict(), indent=2) + "\n", encoding="utf-8")
    return package_root


def load_guideline_criterion_candidate(path: Path) -> GuidelineCriterionCandidate:
    return GuidelineCriterionCandidate.from_dict(json.loads(path.read_text(encoding="utf-8")))


def candidate_summary(candidate: GuidelineCriterionCandidate) -> dict[str, Any]:
    return {
        "candidate_id": candidate.candidate_id,
        "guideline_id": candidate.guideline_id,
        "source_section": candidate.source_section,
        "review_status": candidate.review_status,
        "contract_valid": candidate.validation_results.get("contractValid"),
        "gap_eligible": candidate.proposed_gap_interpretation.get("automaticGapEvaluationEligible"),
    }
