"""Evaluate active StructuredCriterion records against coded patient facts."""

from __future__ import annotations

import os
from typing import Any

from backend.models.finding import Evidence, Finding
from backend.models.structured_criterion import StructuredCriterion
from backend.models.clinical_contract import ClinicalCode
from backend.services.findings.source_strength_policy import map_source_strength_to_severity
from backend.services.knowledge.criterion_evidence import (
    evidence_from_records,
    evidence_records_for_criterion,
)
from backend.services.knowledge.expression_evaluator import evaluate_expression
from backend.services.knowledge.regimen_gates import (
    active_route_ids_for_patient,
    catalog_trigger_rule_match,
    criterion_regimen_gates_match,
    legacy_catalog_rule_match,
    matched_medications_for_criterion,
)
from backend.services.knowledge.guideline_finding_context import (
    build_guideline_gap_presentation,
    build_guideline_pair_presentation,
    clinician_facing_rationale,
    clinician_facing_recommendation,
    pair_clinician_facing_rationale,
    pair_clinician_facing_recommendation,
)
from backend.services.knowledge.evidence_reconciliation import (
    load_dailymed_evidence_for_criteria,
    reconcile_guideline_and_dailymed_evidence,
)
from backend.services.knowledge.medication_pair_matcher import pair_concurrent_exposure_match
from backend.services.knowledge.provenance_policy import (
    PROVENANCE_LEGACY_MIGRATED,
    PROVENANCE_SOURCE_EXTRACTED,
    is_production_eligible_criterion,
)
from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot


def _source_extracted_only_mode() -> bool:
    return os.environ.get("OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY", "").strip() in {
        "1",
        "true",
        "yes",
    }


def _include_extracted_lifecycle() -> bool:
    return os.environ.get("OPENRX_GOVERNED_INCLUDE_EXTRACTED", "").strip() in {
        "1",
        "true",
        "yes",
    }


def _parallel_staging_mode() -> bool:
    return os.environ.get("OPENRX_GOVERNED_PARALLEL", "").strip() in {
        "1",
        "true",
        "yes",
    }


def _lifecycle_allowed(raw: dict[str, Any]) -> bool:
    status = raw.get("lifecycleStatus")
    if status == "active":
        return True
    if _parallel_staging_mode() and status == "technically_validated":
        return True
    if _include_extracted_lifecycle() and status in {"extracted", "validated"}:
        return True
    return False


def _pair_evaluable_criterion(raw: dict[str, Any]) -> bool:
    if raw.get("automaticPairEvaluationEligible") is False:
        return False
    if raw.get("criterionType") != "guideline_medication_pair":
        return False
    derivation = raw.get("evaluatorDerivation") or {}
    return derivation.get("derivationKind") == "concurrent_exposure_requires_review"


def _severity_cap_to_finding_severity(raw: dict[str, Any], default_sev: str) -> str:
    cap = (raw.get("evaluatorPolicy") or {}).get("severityCap")
    if cap == "high":
        return "high"
    if cap == "moderate":
        return "moderate"
    if cap == "low":
        return "low"
    return default_sev


def _gap_evaluable_criterion(raw: dict[str, Any]) -> bool:
    if raw.get("automaticGapEvaluationEligible") is False:
        return False
    if raw.get("criterionType") == "guideline_recommendation":
        return False
    derivation = raw.get("evaluatorDerivation") or {}
    if derivation.get("derivationKind") != "recommended_therapy_absent":
        return False
    return True


def _patient_facts_from_context(
    patient: dict | None,
    medications: list[dict] | None,
    risk_calculators: dict | None = None,
) -> dict[str, Any]:
    patient = patient or {}
    facts: dict[str, Any] = {
        "lab": [],
        "medication": [],
        "diagnosis": [],
        "allergy": [],
        "demographic": [],
        "vital": [],
        "calculator": [],
    }
    labs = patient.get("labs") or {}
    for key, value in labs.items():
        if value is not None:
            facts["lab"].append({"code": key, "value": value, "display": key})
    for med in medications or []:
        if not isinstance(med, dict):
            continue
        generic = med.get("generic_name") or med.get("raw_name")
        if generic:
            facts["medication"].append({
                "code": med.get("rxcui") or generic,
                "value": generic,
                "display": med.get("raw_name") or generic,
            })
    for condition in patient.get("conditions") or []:
        facts["diagnosis"].append({"code": condition, "value": condition, "display": condition})
    for allergy in patient.get("allergies") or []:
        facts["allergy"].append({"code": allergy, "value": allergy, "display": allergy})
    if patient.get("age") is not None:
        facts["demographic"].append({"code": "age", "value": patient["age"], "display": "Age"})
    if patient.get("sex"):
        facts["demographic"].append({"code": "sex", "value": patient["sex"], "display": "Sex"})
    if patient.get("pregnant") is True:
        facts["demographic"].append({"code": "pregnant", "value": True, "display": "Pregnancy"})
    if patient.get("breastfeeding") is True:
        facts["demographic"].append({"code": "breastfeeding", "value": True, "display": "Breastfeeding"})
    vitals = patient.get("vitals") or {}
    for key, value in vitals.items():
        if value is not None:
            facts["vital"].append({"code": key, "value": value, "display": key})
    for calc_key, calc_payload in (risk_calculators or {}).items():
        if not isinstance(calc_payload, dict):
            continue
        score = calc_payload.get("score")
        if score is not None:
            facts["calculator"].append({"code": calc_key, "value": score, "display": calc_key})
    return facts


def _medication_matches_codes(
    medications: list[dict],
    codes: list[ClinicalCode],
) -> list[dict]:
    if not codes:
        return []
    subject_codes = {code.code for code in codes}
    subject_names = {code.display.lower() for code in codes}
    matched: list[dict] = []
    for med in medications or []:
        if not isinstance(med, dict):
            continue
        rxcui = str(med.get("rxcui") or "")
        generic = str(med.get("generic_name") or "").lower()
        raw = str(med.get("raw_name") or "").lower()
        if rxcui in subject_codes or generic in subject_names or any(name in raw for name in subject_names):
            matched.append(med)
    return matched


def _medication_matches_subject(medications: list[dict], criterion: StructuredCriterion) -> list[dict]:
    return _medication_matches_codes(medications, criterion.subjectCodes)


def evaluate_governed_criteria(
    *,
    patient: dict | None,
    medications: list[dict] | None,
    snapshot: KnowledgeSnapshot | None = None,
    risk_calculators: dict | None = None,
) -> list[Finding]:
    """
    Evaluate only ``active`` criteria from the active knowledge snapshot.

    Returns an empty list when no snapshot is active (invariant 8).
    """
    snapshot = snapshot or active_knowledge_snapshot()
    if snapshot is None:
        return []

    patient_facts = _patient_facts_from_context(patient, medications, risk_calculators)
    active_routes = active_route_ids_for_patient(patient)
    dose_override_report: dict | None = None
    findings: list[Finding] = []
    for raw in snapshot.criteria:
        if raw.get("provenanceClassification") == PROVENANCE_LEGACY_MIGRATED:
            continue
        if raw.get("catalogSource") == "legacy_catalog_retired":
            continue
        if raw.get("compatibilityBridge"):
            continue
        if _source_extracted_only_mode():
            if raw.get("provenanceClassification") != PROVENANCE_SOURCE_EXTRACTED:
                continue
            if not is_production_eligible_criterion(raw):
                continue
        elif not _lifecycle_allowed(raw):
            continue
        if (
            raw.get("provenanceClassification") == PROVENANCE_SOURCE_EXTRACTED
            and raw.get("criterionType") == "guideline_gap"
            and not _gap_evaluable_criterion(raw)
        ):
            continue
        if (
            raw.get("provenanceClassification") == PROVENANCE_SOURCE_EXTRACTED
            and raw.get("criterionType") == "guideline_medication_pair"
            and not _pair_evaluable_criterion(raw)
        ):
            continue
        criterion = StructuredCriterion.from_dict(raw)
        if criterion.knowledgeSnapshotId != snapshot.snapshot_id:
            continue
        if not evaluate_expression(criterion.applicability, patient_facts):
            continue
        legacy_med_names: list[str] = []
        dose_check_from_override: dict | None = None
        if raw.get("catalogMatchRule"):
            catalog_ok, catalog_med_names = catalog_trigger_rule_match(
                raw,
                medications or [],
            )
            if not catalog_ok:
                continue
            legacy_med_names = catalog_med_names
        elif raw.get("legacyRuleGates"):
            if raw.get("criterionType") == "dose_override" and dose_override_report is None:
                from backend.services.dosing.override_engine import evaluate_guideline_overrides

                dose_override_report = evaluate_guideline_overrides(
                    medications or [],
                    patient,
                    skip_rules_ensure=True,
                )
            legacy_ok, legacy_med_names = legacy_catalog_rule_match(
                raw,
                patient=patient,
                medications=medications or [],
                risk_calculators=risk_calculators,
                dose_override_report=dose_override_report,
            )
            if not legacy_ok:
                continue
            if raw.get("criterionType") == "dose_override" and dose_override_report:
                rule_id = (raw.get("legacyRuleGates") or {}).get("rule_id")
                for adjustments in dose_override_report.get("by_family", {}).values():
                    for adj in adjustments:
                        if adj.get("rule_id") == rule_id and adj.get("dose_check"):
                            dose_check_from_override = adj["dose_check"]
                            break
                    if dose_check_from_override:
                        break
        elif not criterion_regimen_gates_match(
            raw,
            patient=patient,
            medications=medications or [],
            active_route_ids=active_routes,
            risk_calculators=risk_calculators,
        ):
            continue
        matched_meds = _medication_matches_subject(medications or [], criterion)
        if (
            criterion.subjectCodes
            and not matched_meds
            and not raw.get("legacyRuleGates")
            and not raw.get("catalogMatchRule")
        ):
            continue
        matched_objects = _medication_matches_codes(medications or [], criterion.objectCodes)
        if criterion.objectCodes and not matched_objects:
            continue
        medication = None
        partner_medication = None
        if matched_meds:
            medication = matched_meds[0].get("generic_name") or matched_meds[0].get("raw_name")
        if matched_objects:
            partner_medication = matched_objects[0].get("generic_name") or matched_objects[0].get("raw_name")
        group_medications = matched_medications_for_criterion(raw, medications or [])
        if legacy_med_names and not medication:
            medication = legacy_med_names[0]
        if group_medications and not medication:
            medication = group_medications[0]
        evidence_records = evidence_records_for_criterion(snapshot, criterion)
        evidence_items = evidence_from_records(evidence_records)
        if not evidence_items:
            evidence_items = [Evidence(
                source="Governed knowledge snapshot",
                source_type="label",
                reference_url="",
                citation=criterion.sourceLanguage,
            )]
        severity = map_source_strength_to_severity(
            criterion.sourceStrength,
            source_language=criterion.sourceLanguage,
        )
        if severity is None:
            continue
        if severity == "high":
            sev = "high"
        elif severity == "medium":
            sev = "moderate"
        else:
            sev = "low"
        reference_url = ""
        for item in evidence_items:
            if item.reference_url:
                reference_url = item.reference_url
                break
        matched_condition = raw.get("matchedCondition") or raw.get("triggerId") or raw.get("routeId")
        presentation = None
        if raw.get("criterionType") == "guideline_gap" and raw.get("evaluatorDerivation"):
            presentation = build_guideline_gap_presentation(
                raw=raw,
                patient_facts=patient_facts,
                risk_calculators=risk_calculators,
            )
        elif raw.get("criterionType") == "guideline_medication_pair":
            pair_condition = (raw.get("evaluatorDerivation") or {}).get("pairCondition") or {}
            _matched, subject_names, object_names = pair_concurrent_exposure_match(
                medications=medications or [],
                subject_concepts=pair_condition.get("subjectMedicationConcepts") or [],
                object_concepts=pair_condition.get("objectMedicationConcepts") or [],
            )
            guideline_record = next(
                (
                    record
                    for record in evidence_records
                    if record.get("evidenceRole") == "primary_recommendation"
                ),
                evidence_records[0] if evidence_records else None,
            )
            dailymed_records = load_dailymed_evidence_for_criteria(
                raw.get("relatedDailyMedCriterionIds") or [],
                snapshot_id=str(
                    raw.get("relatedDailyMedSnapshotId")
                    or "snap_2026_08_dailymed_combined_v1"
                ),
            )
            semantics = (
                (raw.get("evaluatorDerivation") or {})
                .get("clinicalActionSemantics", {})
                .get("sourcePrimary")
            )
            reconciliation = reconcile_guideline_and_dailymed_evidence(
                guideline_record=guideline_record,
                dailymed_records=dailymed_records,
                guideline_semantics=[semantics] if semantics else [],
            )
            presentation = build_guideline_pair_presentation(
                raw=raw,
                subject_medications=subject_names,
                object_medications=object_names,
                reconciliation=reconciliation,
            )
            if medication is None and subject_names:
                medication = subject_names[0]
            if partner_medication is None and object_names:
                partner_medication = object_names[0]
            for record in dailymed_records:
                evidence_items.append(
                    Evidence(
                        source=record.get("sourceTitle") or "DailyMed label",
                        source_type=record.get("sourceType") or "label",
                        reference_url=record.get("canonicalUrl") or "",
                        citation=record.get("excerpt") or "",
                    )
                )
        extra = {
            "structured_criterion_id": criterion.id,
            "knowledge_snapshot_id": snapshot.snapshot_id,
            "source_language": criterion.sourceLanguage,
            "source_action": criterion.sourceAction,
            "source_strength": criterion.sourceStrength,
            "drug1": medication,
            "drug2": partner_medication,
        }
        if presentation:
            extra.update(presentation)
            if raw.get("criterionType") == "guideline_medication_pair":
                extra["presentation_layers"] = {
                    "guideline_recommendation": presentation.get("guideline_recommendation"),
                    "medication_pair_applicability": presentation.get("medication_pair_applicability"),
                    "pair_exposure_derivation": presentation.get("pair_exposure_derivation"),
                    "evidence_reconciliation": presentation.get("evidence_reconciliation"),
                    "clinician_review_recommendation": presentation.get("clinician_review_recommendation"),
                }
            else:
                extra["presentation_layers"] = {
                    "guideline_recommendation": presentation.get("guideline_recommendation"),
                    "patient_eligibility": presentation.get("patient_eligibility"),
                    "therapy_absence_derivation": presentation.get("therapy_absence_derivation"),
                    "clinician_review_recommendation": presentation.get("clinician_review_recommendation"),
                }
        if matched_condition:
            extra["matched_condition"] = matched_condition
        if dose_check_from_override:
            extra["dose_check"] = dose_check_from_override
        if medication and partner_medication:
            extra["pair_label"] = f"{medication} + {partner_medication}"
        if presentation and raw.get("criterionType") == "guideline_medication_pair":
            rationale = pair_clinician_facing_rationale(raw, presentation)
            recommendation = pair_clinician_facing_recommendation(raw)
        elif presentation:
            rationale = clinician_facing_rationale(raw, presentation)
            recommendation = clinician_facing_recommendation(raw)
        else:
            rationale = criterion.sourceLanguage
            recommendation = criterion.sourceAction
        if dose_check_from_override and dose_check_from_override.get("note") and not presentation:
            rationale = str(dose_check_from_override["note"])
        sev = _severity_cap_to_finding_severity(raw, sev)
        if patient and "{potassium}" in rationale:
            potassium = (patient.get("labs") or {}).get("potassium")
            if potassium is not None:
                rationale = rationale.replace("{potassium}", f"{float(potassium):g}")
        headline = raw.get("headline") or extra.get("pair_label")
        finding_medications = [
            name for name in [medication, partner_medication] if name
        ] or legacy_med_names or group_medications or None
        findings.append(Finding(
            category=criterion.criterionType,
            severity=sev,
            recommendation=recommendation,
            rationale=rationale,
            evidence=evidence_items,
            confidence="high",
            medication=medication,
            medications=finding_medications,
            finding_id=criterion.id,
            engine="governed_criteria",
            match_type="structured_criterion",
            reference_url=reference_url,
            headline=headline,
            extra=extra,
        ))
    return findings
