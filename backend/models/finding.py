"""
Canonical clinical finding model.

All engines should converge on Finding + Evidence before catalog merge.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from backend.models.evidence_domains import resolve_evidence_provenance
from backend.services.reports.evidence_metadata import enrich_catalog_entry

SEVERITY_RANK = {"none": 0, "low": 1, "moderate": 2, "high": 3, "major": 3, "critical": 4}
PRIORITY_BY_SEVERITY = {
    "critical": "high",
    "major": "high",
    "high": "high",
    "moderate": "moderate",
    "needs_review": "moderate",
    "low": "low",
    "none": "low",
}

CATEGORY_TO_LEGACY_FINDING_TYPE = {
    "contraindication": "contraindication",
    "renal_dose": "renal_dose_adjustment",
    "hepatic_dose": "hepatic_dose",
    "pregnancy": "pregnancy_safety",
    "lactation": "lactation_safety",
    "deprescribing": "deprescribing",
    "geriatric_safety": "geriatric_safety",
    "guideline_gap": "guideline_gap",
    "guideline_optimization": "guideline_optimization",
    "interaction": "interaction",
    "allergy": "allergy_conflict",
}

HEADLINE_BY_CATEGORY = {
    "contraindication": "Contraindicated",
    "renal_dose": "Renal dose adjustment",
    "hepatic_dose": "Hepatic dose adjustment",
    "pregnancy": "Pregnancy safety review",
    "lactation": "Breastfeeding safety review",
    "deprescribing": "Deprescribing review",
    "geriatric_safety": "Geriatric safety review",
    "guideline_gap": "Guideline therapy gap",
    "guideline_optimization": "Guideline optimization",
    "interaction": "Interaction",
    "allergy": "Allergy conflict",
}


def _normalize_token(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def normalize_confidence(value: str | None) -> str:
    if value in {"high", "moderate", "low"}:
        return value
    if value in {"major", "critical"}:
        return "high"
    return "moderate"


DEFAULT_REFERENCE_URL = "https://dailymed.nlm.nih.gov/"


@dataclass
class Evidence:
    source: str
    source_type: str
    reference_url: str
    citation: str | None = None
    evidence_excerpt: str | None = None
    retrieved_at: str | None = None
    last_updated: str | None = None
    confidence: str = "unknown"
    section: str | None = None
    # Optional presentation fields (survive catalog ↔ UI round-trips).
    role: str | None = None
    document_title: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "source": self.source,
            "source_type": self.source_type,
            "reference_url": self.reference_url,
            "citation": self.citation,
            "evidence_excerpt": self.evidence_excerpt,
            "retrieved_at": self.retrieved_at,
            "last_updated": self.last_updated,
            "confidence": self.confidence,
            "section": self.section,
            "role": self.role,
            "document_title": self.document_title,
        }
        return {key: value for key, value in payload.items() if value is not None}


def _source_type_from_legacy(value: str | None) -> str:
    match = (value or "").lower()
    if match in {"lactmed_record", "mothertobaby_record", "guideline_rag"}:
        return "retrieved"
    if match in {"curated_rule", "deprescribing_rule", "guideline_optimizer_rule"}:
        return "guideline"
    if match in {"label", "label_contraindication", "label_lactation", "renal_dose", "interaction", "allergy"}:
        return "label"
    return "curated"


def _is_supporting_evidence_dict(item: dict) -> bool:
    """MedlinePlus / patient-education rows must keep their own URL (never inherit DailyMed)."""
    role = str(item.get("role") or "").lower()
    if role in {"patient_education", "supporting"}:
        return True
    source = str(item.get("source") or "").lower()
    section = str(item.get("section") or "").lower()
    return (
        "medlineplus" in source
        or "medline plus" in source
        or "patient drug information" in section
    )


@dataclass
class Finding:
    category: str
    severity: str
    recommendation: str
    rationale: str
    evidence: list[Evidence]
    confidence: str
    medication: str | None = None
    medications: list[str] | None = None
    rule_id: str | None = None
    engine: str | None = None
    patient_context: dict | None = None
    potential_consequence: str | None = None
    monitoring: str | None = None
    follow_up: str | None = None
    finding_id: str | None = None
    display_name: str | None = None
    headline: str | None = None
    legacy_finding_type: str | None = None
    match_type: str | None = None
    reference_url: str | None = None
    # Authoritative evidence provenance (domain + source). Optional; inferred when missing.
    evidence_domain: str | None = None
    evidence_source: str | None = None
    evidence_document: str | None = None
    evidence_version: str | None = None
    evidence_url: str | None = None
    therapeutic_alternatives: list[dict] = field(default_factory=list)
    audit: dict[str, Any] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def resolved_provenance(self) -> dict[str, str | None]:
        return resolve_evidence_provenance(
            category=self.category,
            engine=self.engine,
            match_type=self.match_type,
            legacy_finding_type=self.legacy_finding_type,
            evidence_items=self.evidence,
            reference_url=self.reference_url,
            evidence_domain=self.evidence_domain,
            evidence_source=self.evidence_source,
            evidence_document=self.evidence_document,
            evidence_version=self.evidence_version,
            evidence_url=self.evidence_url,
        )

    def apply_provenance_defaults(self) -> Finding:
        """Fill empty provenance fields from category/evidence (mutates self)."""
        resolved = self.resolved_provenance()
        if not self.evidence_domain:
            self.evidence_domain = resolved.get("evidence_domain")
        if not self.evidence_source:
            self.evidence_source = resolved.get("evidence_source")
        if not self.evidence_document:
            self.evidence_document = resolved.get("evidence_document")
        if not self.evidence_version:
            self.evidence_version = resolved.get("evidence_version")
        if not self.evidence_url:
            self.evidence_url = resolved.get("evidence_url")
        return self

    def resolved_finding_id(self) -> str:
        if self.finding_id:
            return self.finding_id
        if self.rule_id:
            return str(self.rule_id).upper()
        med_token = _normalize_token(self.medication) or "medication"
        category_token = _normalize_token(self.category) or "finding"
        return f"{category_token}_{med_token}".upper()

    def legacy_finding_type_value(self) -> str:
        if self.legacy_finding_type:
            return self.legacy_finding_type
        if self.category == "allergy" and self.extra.get("allergy_caution"):
            return "allergy_caution"
        return CATEGORY_TO_LEGACY_FINDING_TYPE.get(self.category, self.category)

    def priority(self) -> str:
        if self.extra.get("priority"):
            return str(self.extra["priority"])
        return PRIORITY_BY_SEVERITY.get(self.severity, "low")

    def headline_value(self) -> str:
        if self.headline:
            return self.headline
        if self.category == "allergy" and self.extra.get("allergy_caution"):
            return "Use with caution"
        if self.severity in {"high", "major", "critical"} and self.category == "contraindication":
            return "Contraindicated"
        return HEADLINE_BY_CATEGORY.get(self.category, "Safety concern")

    def evidence_dicts(self) -> list[dict]:
        items: list[dict] = []
        for item in self.evidence:
            payload = item.to_dict()
            payload.setdefault("type", self.match_type or self.category)
            if self.rule_id and "rule_id" not in payload:
                payload["rule_id"] = self.rule_id
            items.append(payload)
        return items

    def evidence_sources(self) -> list[str]:
        labels: list[str] = []
        seen: set[str] = set()
        for item in self.evidence:
            label = item.source
            if label and label not in seen:
                seen.add(label)
                labels.append(label)
        return labels

    def to_catalog_entry(self) -> dict[str, Any]:
        finding_id = self.resolved_finding_id()
        provenance = self.resolved_provenance()
        reference_url = self.reference_url or provenance.get("evidence_url")
        if not reference_url:
            for item in self.evidence:
                if item.reference_url:
                    reference_url = item.reference_url
                    break

        entry: dict[str, Any] = {
            "finding_id": finding_id,
            "category": self.category,
            "medication": self.medication,
            "display_name": self.display_name or self.medication,
            "finding_type": self.legacy_finding_type_value(),
            "headline": self.headline_value(),
            "clinical_reason": self.rationale,
            "severity": self.severity,
            "priority": self.priority(),
            "recommendation": self.recommendation,
            "evidence": self.evidence_dicts(),
            "evidence_sources": self.evidence_sources(),
            "references": [],
            "confidence": normalize_confidence(self.confidence),
            "engine": self.engine,
            "rule_id": self.rule_id,
            "match_type": self.match_type,
            "reference_url": reference_url,
            "evidence_domain": provenance.get("evidence_domain"),
            "evidence_source": provenance.get("evidence_source"),
            "evidence_document": provenance.get("evidence_document"),
            "evidence_version": provenance.get("evidence_version"),
            "evidence_url": provenance.get("evidence_url") or reference_url,
            "rationale": self.rationale,
            "potential_consequence": self.potential_consequence,
            "monitoring": self.monitoring,
            "follow_up": self.follow_up,
        }
        if self.medications:
            entry["matched_medications"] = list(self.medications)
        if self.patient_context:
            entry["patient_context"] = self.patient_context
        if self.evidence_sources():
            entry["source"] = self.evidence_sources()[0]
        if self.therapeutic_alternatives:
            entry["therapeutic_alternatives"] = self.therapeutic_alternatives
            entry["alternatives"] = self.therapeutic_alternatives
        if self.extra.get("pair_label"):
            entry["pair_label"] = self.extra["pair_label"]
        if self.extra.get("drug1"):
            entry["drug1"] = self.extra["drug1"]
        if self.extra.get("drug2"):
            entry["drug2"] = self.extra["drug2"]
        if self.extra.get("guideline"):
            entry["guideline"] = self.extra["guideline"]
        if self.extra.get("document_id"):
            entry["document_id"] = self.extra["document_id"]
        if self.extra.get("route_id"):
            entry["route_id"] = self.extra["route_id"]
        if self.extra.get("child_pugh_class"):
            entry["child_pugh_class"] = self.extra["child_pugh_class"]
        if self.extra.get("action"):
            entry["action"] = self.extra["action"]
        if self.extra.get("evidence_metadata"):
            entry["evidence_metadata"] = self.extra["evidence_metadata"]
        if self.extra.get("dailymed"):
            entry["dailymed"] = self.extra["dailymed"]
        if self.extra.get("mothertobaby"):
            entry["mothertobaby"] = self.extra["mothertobaby"]
        if self.extra.get("lactmed"):
            entry["lactmed"] = self.extra["lactmed"]
        if self.extra.get("supporting_references"):
            entry["supporting_references"] = self.extra["supporting_references"]
        if self.extra.get("dose_check"):
            entry["dose_check"] = self.extra["dose_check"]
        if self.extra.get("medlineplus_status"):
            entry["medlineplus_status"] = self.extra["medlineplus_status"]
        if self.extra.get("structured_criterion_id"):
            entry["structured_criterion_id"] = self.extra["structured_criterion_id"]
        if self.extra.get("knowledge_snapshot_id"):
            entry["knowledge_snapshot_id"] = self.extra["knowledge_snapshot_id"]
        if self.extra.get("source_language"):
            entry["source_language"] = self.extra["source_language"]
        if self.extra.get("source_action"):
            entry["source_action"] = self.extra["source_action"]
        if self.extra.get("source_strength"):
            entry["source_strength"] = self.extra["source_strength"]
        if self.extra.get("matched_condition"):
            entry["matched_condition"] = self.extra["matched_condition"]
        if self.audit:
            entry["audit"] = self.audit

        return enrich_catalog_entry(entry)

    @classmethod
    def from_legacy_medication_finding(cls, finding: dict, *, medication: str, display_name: str | None) -> Finding:
        category_map = {
            "contraindication": "contraindication",
            "renal_impairment": "renal_dose",
            "renal_dose_adjustment": "renal_dose",
            "pregnancy": "pregnancy",
            "allergy_conflict": "allergy",
            "allergy_caution": "allergy",
            "interaction": "interaction",
        }
        finding_type = finding.get("finding_type") or "contraindication"
        category = category_map.get(finding_type, finding_type)
        evidence: list[Evidence] = []
        for item in finding.get("evidence") or [{}]:
            if not isinstance(item, dict):
                continue
            supporting = _is_supporting_evidence_dict(item)
            item_url = item.get("reference_url") or item.get("url")
            # Supporting/MedlinePlus must never inherit the finding's DailyMed URL —
            # that collapses both sources into one clickable link after URL dedupe.
            if supporting and not item_url:
                continue
            reference_url = (
                item_url
                or (None if supporting else finding.get("reference_url"))
                or DEFAULT_REFERENCE_URL
            )
            evidence.append(
                Evidence(
                    source=item.get("source") or finding.get("source") or "FDA label",
                    source_type=item.get("source_type")
                    or _source_type_from_legacy(item.get("type") or finding_type),
                    reference_url=reference_url,
                    citation=item.get("citation") or finding.get("recommendation"),
                    evidence_excerpt=item.get("evidence_excerpt"),
                    retrieved_at=item.get("retrieved_at"),
                    last_updated=item.get("last_updated") or item.get("last_reviewed"),
                    confidence=item.get("confidence") or "unknown",
                    section=item.get("section"),
                    role=item.get("role") or ("patient_education" if supporting else None),
                    document_title=item.get("document_title") or item.get("title"),
                )
            )
        if not evidence:
            evidence = [
                Evidence(
                    source=finding.get("source") or "FDA label",
                    source_type=_source_type_from_legacy(finding_type),
                    reference_url=finding.get("reference_url") or DEFAULT_REFERENCE_URL,
                    citation=finding.get("recommendation"),
                    confidence="unknown",
                )
            ]
        match_type = finding.get("match_type") or (
            (finding.get("evidence") or [{}])[0].get("type")
            if finding.get("evidence")
            else None
        )
        # Allergy findings keep Medication Safety domain. Primary source is
        # DailyMed when present; MedlinePlus-only OR findings may cite MedlinePlus.
        from backend.models.evidence_domains import EvidenceDomain, EvidenceSource

        evidence_source = finding.get("evidence_source")
        evidence_domain = finding.get("evidence_domain")
        if category == "allergy":
            evidence_domain = evidence_domain or EvidenceDomain.MEDICATION_SAFETY
            if evidence_source == EvidenceSource.MEDLINEPLUS or (
                match_type or ""
            ).lower() == "medlineplus_allergy":
                evidence_source = EvidenceSource.MEDLINEPLUS
            else:
                evidence_source = evidence_source or EvidenceSource.DAILYMED
                if evidence_source == EvidenceSource.MEDLINEPLUS:
                    evidence_source = EvidenceSource.DAILYMED
        finding_obj = cls(
            category=category,
            severity=finding.get("severity") or "moderate",
            recommendation=finding.get("recommendation") or "",
            rationale=finding.get("clinical_reason") or "",
            evidence=evidence,
            confidence=normalize_confidence(finding.get("confidence")),
            medication=medication,
            finding_id=finding.get("issue_id") or finding.get("finding_id"),
            display_name=display_name,
            headline=finding.get("headline"),
            legacy_finding_type=finding_type,
            match_type=match_type,
            reference_url=finding.get("reference_url"),
            evidence_domain=evidence_domain,
            evidence_source=evidence_source,
            evidence_document=finding.get("evidence_document"),
            evidence_version=finding.get("evidence_version"),
            evidence_url=finding.get("evidence_url"),
            therapeutic_alternatives=finding.get("therapeutic_alternatives") or finding.get("alternatives") or [],
            potential_consequence=finding.get("potential_consequence"),
            monitoring=finding.get("monitoring"),
            follow_up=finding.get("follow_up"),
            engine="medication_safety" if category != "allergy" else "allergies",
            audit=finding.get("audit"),
            extra={
                "priority": finding.get("priority"),
                "pair_label": finding.get("pair_label"),
                "allergy_caution": finding_type == "allergy_caution",
                "supporting_references": finding.get("supporting_references") or [],
                "medlineplus_status": finding.get("medlineplus_status"),
                "section": finding.get("section"),
                "label_excerpt": finding.get("label_excerpt"),
            },
        )
        return finding_obj.apply_provenance_defaults()
