"""Merge stage — combine legacy and governed findings."""

from __future__ import annotations

from backend.models.finding import Finding
from backend.services.intelligence.families.contraindications import (
    is_contraindication_family_finding,
)
from backend.services.intelligence.families.interactions import is_interaction_family_finding
from backend.services.intelligence.families.hepatic_dosing import is_hepatic_dose_family_finding
from backend.services.intelligence.families.lactation_guidance import is_lactation_guidance_family_finding
from backend.services.intelligence.families.pregnancy_dosing import is_pregnancy_dose_family_finding
from backend.services.intelligence.families.reproductive_safety import is_reproductive_safety_family_finding
from backend.services.intelligence.families.geriatric_safety import is_geriatric_safety_family_finding
from backend.services.intelligence.families.deprescribing import is_deprescribing_family_finding
from backend.services.intelligence.families.guideline_gaps import is_guideline_gaps_family_finding
from backend.services.intelligence.families.substance_related_risk import (
    is_substance_related_risk_family_finding,
)
from backend.services.intelligence.families.renal_dosing import is_renal_dose_family_finding
from backend.services.intelligence.stages.match import GENERIC_WORKFLOW_CRITERION_IDS
from backend.services.knowledge.snapshot import governed_clinical_mode


def merge_findings(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
    generic_findings: list[Finding] | None = None,
    allergy_findings: list[Finding] | None = None,
    contraindication_findings: list[Finding] | None = None,
    interaction_findings: list[Finding] | None = None,
    renal_dose_findings: list[Finding] | None = None,
    hepatic_dose_findings: list[Finding] | None = None,
    pregnancy_dose_findings: list[Finding] | None = None,
    reproductive_safety_findings: list[Finding] | None = None,
    geriatric_safety_findings: list[Finding] | None = None,
    deprescribing_findings: list[Finding] | None = None,
    guideline_gaps_findings: list[Finding] | None = None,
    substance_related_risk_findings: list[Finding] | None = None,
    lactation_guidance_findings: list[Finding] | None = None,
) -> list[Finding]:
    mode = governed_clinical_mode()
    if mode == "governed":
        merged = list(governed_findings)
    elif mode == "parallel" and governed_findings:
        merged = list(legacy_findings) + list(governed_findings)
    else:
        merged = list(legacy_findings)

    if allergy_findings is not None:
        merged = [finding for finding in merged if finding.category != "allergy"]
        merged.extend(allergy_findings)

    if contraindication_findings is not None:
        merged = [
            finding for finding in merged
            if not is_contraindication_family_finding(finding)
        ]
        merged.extend(contraindication_findings)

    if interaction_findings is not None:
        merged = [
            finding for finding in merged
            if not is_interaction_family_finding(finding)
        ]
        merged.extend(interaction_findings)

    if renal_dose_findings is not None:
        merged = [
            finding for finding in merged
            if not is_renal_dose_family_finding(finding)
        ]
        merged.extend(renal_dose_findings)

    if hepatic_dose_findings is not None:
        merged = [
            finding for finding in merged
            if not is_hepatic_dose_family_finding(finding)
        ]
        merged.extend(hepatic_dose_findings)

    if pregnancy_dose_findings is not None:
        merged = [
            finding for finding in merged
            if not is_pregnancy_dose_family_finding(finding)
        ]
        merged.extend(pregnancy_dose_findings)

    if reproductive_safety_findings is not None:
        merged = [
            finding for finding in merged
            if not is_reproductive_safety_family_finding(finding)
        ]
        merged.extend(reproductive_safety_findings)

    if geriatric_safety_findings is not None:
        merged = [
            finding for finding in merged
            if not is_geriatric_safety_family_finding(finding)
        ]
        merged.extend(geriatric_safety_findings)

    if deprescribing_findings is not None:
        merged = [
            finding for finding in merged
            if not is_deprescribing_family_finding(finding)
        ]
        merged.extend(deprescribing_findings)

    if guideline_gaps_findings is not None:
        merged = [
            finding for finding in merged
            if not is_guideline_gaps_family_finding(finding)
        ]
        merged.extend(guideline_gaps_findings)

    if substance_related_risk_findings is not None:
        merged = [
            finding for finding in merged
            if not is_substance_related_risk_family_finding(finding)
        ]
        merged.extend(substance_related_risk_findings)

    if lactation_guidance_findings is not None:
        merged = [
            finding for finding in merged
            if not is_lactation_guidance_family_finding(finding)
        ]
        merged.extend(lactation_guidance_findings)

    if not generic_findings:
        return merged

    generic_ids = {
        finding.finding_id
        for finding in generic_findings
        if finding.finding_id in GENERIC_WORKFLOW_CRITERION_IDS
    }
    if not generic_ids:
        return merged

    filtered = [
        finding
        for finding in merged
        if finding.finding_id not in generic_ids
    ]
    return filtered + list(generic_findings)

