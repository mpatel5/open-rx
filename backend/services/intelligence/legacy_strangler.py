"""Registry of legacy engines being strangled by the generic Clinical Intelligence pipeline."""

from __future__ import annotations

from backend.services.intelligence.stages.match import GENERIC_WORKFLOW_CRITERION_IDS

# Criterion ids now produced by generic Match/Compare in ClinicalIntelligencePipeline.
STRANGLED_CRITERION_IDS = GENERIC_WORKFLOW_CRITERION_IDS

# Legacy modules scheduled for strangling once parity is green per workflow.
LEGACY_ENGINE_MODULES = {
    "interactions": "backend.services.clinical.interaction_detection",
    "contraindications": "backend.services.clinical.contraindication_detection",
    "therapeutic_alternatives": "backend.services.optimization.therapeutic_alternatives",
    "guideline_optimizer": "backend.services.optimization.guideline_optimizer",
    "deprescribing": "backend.services.optimization.deprescribing",
}


def is_strangled_criterion(criterion_id: str | None) -> bool:
    return bool(criterion_id and criterion_id in STRANGLED_CRITERION_IDS)
