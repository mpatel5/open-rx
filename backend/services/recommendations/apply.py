"""Apply Family #13 recommendations to findings and legacy report payloads."""

from __future__ import annotations

import re
from typing import Any

from backend.models.finding import Finding
from backend.models.recommendation_contract import ClinicalRecommendation
from backend.services.optimization.therapeutic_alternatives import (
    drug_classes_for_medication,
    suggest_therapeutic_alternatives,
)


def _normalize(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").strip().lower()).strip()


def _finding_lookup_keys(finding: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    for key in ("finding_id", "issue_id", "rule_id"):
        value = finding.get(key)
        if not value:
            continue
        text = str(value)
        keys.append(text)
        keys.append(text.upper())
    return keys


def _legacy_alternatives_for_report_finding(
    recommendations: list[ClinicalRecommendation],
    finding: dict[str, Any],
) -> list[dict[str, Any]]:
    lookup_keys = set(_finding_lookup_keys(finding))
    alts: list[dict[str, Any]] = []
    seen: set[tuple[str | None, str]] = set()
    for recommendation in recommendations:
        if not lookup_keys.intersection(recommendation.supporting_findings):
            continue
        entry = recommendation.to_legacy_alternative()
        key = (entry.get("alternative"), entry.get("suggestion") or "")
        if key in seen:
            continue
        seen.add(key)
        alts.append(entry)
    return alts


def _legacy_alternatives_for_medication(
    recommendations: list[ClinicalRecommendation],
    *,
    medication: str | None,
) -> list[dict[str, Any]]:
    med_token = _normalize(medication)
    if not med_token:
        return []
    alts: list[dict[str, Any]] = []
    seen: set[tuple[str | None, str]] = set()
    for recommendation in recommendations:
        target = _normalize(recommendation.target_medication)
        if not target or med_token not in target and target not in med_token:
            continue
        entry = recommendation.to_legacy_alternative()
        key = (entry.get("alternative"), entry.get("suggestion") or "")
        if key in seen:
            continue
        seen.add(key)
        alts.append(entry)
    return alts


def attach_catalog_alternatives_to_finding_dict(
    finding: dict,
    *,
    medication: str,
    display_name: str | None = None,
    medications: list[dict[str, Any]] | None = None,
    patient: dict[str, Any] | None = None,
    egfr: float | None = None,
    catalog: dict[str, Any] | None = None,
) -> None:
    """Standalone catalog attach for legacy report builders outside the CI pipeline."""
    alternatives = suggest_therapeutic_alternatives(
        finding,
        medication=medication,
        display_name=display_name,
        drug_classes=drug_classes_for_medication(medication, medications),
        patient=patient,
        egfr=egfr,
        catalog=catalog,
    )
    if alternatives:
        finding["therapeutic_alternatives"] = alternatives


def apply_recommendations_to_findings(
    findings: list[Finding],
    recommendations: list[ClinicalRecommendation],
) -> None:
    for finding in findings:
        alts = _legacy_alternatives_for_report_finding(
            recommendations,
            {
                "finding_id": finding.resolved_finding_id(),
                "rule_id": finding.rule_id,
            },
        )
        if alts:
            finding.therapeutic_alternatives = alts


def apply_recommendations_to_report_findings(
    report: dict[str, Any] | None,
    recommendations: list[ClinicalRecommendation],
    *,
    findings_key: str = "findings",
) -> None:
    if not report:
        return
    for finding in report.get(findings_key) or []:
        alts = _legacy_alternatives_for_report_finding(recommendations, finding)
        if not alts:
            alts = _legacy_alternatives_for_medication(
                recommendations,
                medication=finding.get("medication") or finding.get("display_name"),
            )
        if alts:
            finding["therapeutic_alternatives"] = alts
            finding["alternatives"] = alts


def apply_recommendations_to_safety_report(
    safety_report: dict[str, Any],
    recommendations: list[ClinicalRecommendation],
    *,
    medications: list[dict[str, Any]] | None = None,
    patient: dict[str, Any] | None = None,
    egfr: float | None = None,
) -> None:
    patient = patient or {}
    if egfr is None:
        egfr = (patient.get("labs") or {}).get("egfr")
    for bucket in safety_report.get("medications") or []:
        medication = bucket.get("medication") or bucket.get("display_name")
        for finding in bucket.get("findings") or []:
            alts = _legacy_alternatives_for_report_finding(recommendations, finding)
            if not alts:
                alts = _legacy_alternatives_for_medication(recommendations, medication=medication)
            if alts:
                finding["therapeutic_alternatives"] = alts
            elif not finding.get("therapeutic_alternatives"):
                attach_catalog_alternatives_to_finding_dict(
                    finding,
                    medication=medication,
                    display_name=bucket.get("display_name"),
                    medications=medications,
                    patient=patient,
                    egfr=egfr,
                )
