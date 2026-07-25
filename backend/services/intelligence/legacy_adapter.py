"""Compatibility adapter for legacy clinical engines during migration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.models.finding import Finding
from backend.services.findings.adapters import collect_pipeline_findings
from backend.services.knowledge.contraindication_parity import (
    compare_ace_pregnancy_parity,
    compare_thiazide_anuria_parity,
)
from backend.services.knowledge.deprescribing_parity import compare_beers_benzodiazepine_parity
from backend.services.knowledge.dose_override_parity import compare_zolpidem_geriatric_max_parity
from backend.services.knowledge.geriatric_parity import compare_long_acting_benzodiazepine_parity
from backend.services.knowledge.guideline_parity import (
    compare_af_anticoagulation_gap_parity,
    compare_hyperkalemia_raas_triple_parity,
)
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.interaction_parity import compare_warfarin_nsaid_parity
from backend.services.knowledge.renal_parity import compare_renal_metformin_parity
from backend.services.knowledge.snapshot import governed_clinical_mode


@dataclass
class LegacyClinicalBundle:
    medication_safety_report_full: dict[str, Any]
    dose_adjustment_report: dict[str, Any]
    lactation_report: dict[str, Any]
    pregnancy_report: dict[str, Any]
    deprescribing_report: dict[str, Any]
    geriatric_safety_report: dict[str, Any]
    guideline_report: dict[str, Any]
    patient: dict[str, Any]
    medications: list[dict[str, Any]]
    risk_calculators: dict[str, Any] = field(default_factory=dict)


@dataclass
class LegacyClinicalOutput:
    legacy_findings: list[Finding]
    governed_findings: list[Finding]
    governed_slice_parity: dict[str, Any] | None = None


class LegacyClinicalAdapter:
    """Runs existing engine outputs through finding adapters without changing behavior."""

    def produce_findings(self, bundle: LegacyClinicalBundle) -> LegacyClinicalOutput:
        legacy_findings = collect_pipeline_findings(
            medication_safety_report=bundle.medication_safety_report_full,
            dose_adjustment_report=bundle.dose_adjustment_report,
            lactation_report=bundle.lactation_report,
            pregnancy_report=bundle.pregnancy_report,
            deprescribing_report=bundle.deprescribing_report,
            geriatric_safety_report=bundle.geriatric_safety_report,
            guideline_report=bundle.guideline_report,
        )
        governed_findings = evaluate_governed_criteria(
            patient=bundle.patient,
            medications=bundle.medications,
            risk_calculators=bundle.risk_calculators,
        )
        parity = self._build_parity(
            legacy_findings=legacy_findings,
            governed_findings=governed_findings,
            bundle=bundle,
        )
        return LegacyClinicalOutput(
            legacy_findings=legacy_findings,
            governed_findings=governed_findings,
            governed_slice_parity=parity,
        )

    def _build_parity(
        self,
        *,
        legacy_findings: list[Finding],
        governed_findings: list[Finding],
        bundle: LegacyClinicalBundle,
    ) -> dict[str, Any] | None:
        if governed_clinical_mode() != "parallel":
            return None
        return {
            "renal_metformin_egfr30": compare_renal_metformin_parity(
                legacy_findings=legacy_findings,
                governed_findings=governed_findings,
                patient=bundle.patient,
            ),
            "interaction_warfarin_nsaid": compare_warfarin_nsaid_parity(
                legacy_findings=legacy_findings,
                governed_findings=governed_findings,
            ),
            "contraindication_ace_pregnancy": compare_ace_pregnancy_parity(
                legacy_findings=legacy_findings,
                governed_findings=governed_findings,
            ),
            "contraindication_thiazide_anuria": compare_thiazide_anuria_parity(
                legacy_findings=legacy_findings,
                governed_findings=governed_findings,
            ),
            "guideline_hyperkalemia_raas_triple": compare_hyperkalemia_raas_triple_parity(
                legacy_findings=legacy_findings,
                governed_findings=governed_findings,
            ),
            "guideline_af_anticoagulation_gap": compare_af_anticoagulation_gap_parity(
                legacy_findings=legacy_findings,
                governed_findings=governed_findings,
            ),
            "deprescribing_beers_benzodiazepine": compare_beers_benzodiazepine_parity(
                legacy_findings=legacy_findings,
                governed_findings=governed_findings,
            ),
            "geriatric_long_acting_benzodiazepine": compare_long_acting_benzodiazepine_parity(
                legacy_findings=legacy_findings,
                governed_findings=governed_findings,
            ),
            "dose_override_zolpidem_geriatric_max": compare_zolpidem_geriatric_max_parity(
                legacy_adjustments=(bundle.dose_adjustment_report.get("geriatric") or {}).get("adjustments") or [],
                governed_findings=governed_findings,
            ),
        }
