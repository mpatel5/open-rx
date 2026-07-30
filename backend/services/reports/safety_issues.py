"""
OpenRx Module: Medication Safety Report

HARDCODED
----------
• Finding type aliases, trigger display labels, headline/reason templates

CURATED
-------
• Therapeutic alternatives attached via therapeutic_alternatives.json

DYNAMIC
-------
• Merges live contraindication, renal dose, allergy, and interaction module outputs
• Dedupes overlapping contra + renal signals per medication
"""

from __future__ import annotations

import re

from backend.services.optimization.therapeutic_alternatives import (
    attach_therapeutic_alternatives_to_finding,
)
from backend.services.normalization.rxnorm import _clean_lookup_name
from backend.services.reports.clinical_text import (
    clean_clinical_text,
    is_usable_renal_dose_guidance,
    truncate_excerpt,
)
from backend.services.reports.evidence_summary import clinical_evidence_summary

SEVERITY_RANK = {"none": 0, "low": 1, "moderate": 2, "high": 3, "needs_review": 1}

PRIORITY_RANK = {"none": 0, "low": 1, "moderate": 2, "high": 3, "needs_review": 1}

ISSUE_TYPE_ALIASES = {
    "severe_renal_impairment": "renal_impairment",
}

TRIGGER_DISPLAY = {
    "severe_renal_impairment": "Severe renal impairment",
    "renal_impairment": "Renal impairment",
    "pregnancy": "Pregnancy",
    "anuria": "Anuria",
}

FINDING_TYPE_ALIASES = {
    "severe_renal_impairment": "renal_impairment",
    "renal_dose": "renal_impairment",
}

SECTION_HEADER_RE = re.compile(
    r"^(CONTRAINDICATIONS|WARNINGS|BOXED WARNING|PRECAUTIONS|DRUG INTERACTIONS)\s*",
    re.IGNORECASE,
)

EVIDENCE_SOURCE_RANK = {
    "fda label": 0,
    "fda dailymed": 0,
    "fda renal dosing": 1,
    "curated safety rule": 2,
    "curated rule": 2,
    "rxnorm ingredient identity": 5,
    # Patient education is supporting only — never sorts ahead of clinical evidence.
    "medlineplus": 90,
}


def _normalize(value: str | None) -> str:
    return (value or "").strip().lower()


def _normalize_medication_name(value: str | None) -> str:
    norm = _normalize(value)
    if not norm:
        return ""
    cleaned = _clean_lookup_name(norm).strip().lower()
    return cleaned or norm


def _title_case_medication(name: str) -> str:
    if not name:
        return ""
    if name != name.lower():
        return name
    return name.title()


def _canonical_finding_type(issue_type: str) -> str:
    return FINDING_TYPE_ALIASES.get(issue_type, ISSUE_TYPE_ALIASES.get(issue_type, issue_type))


def _max_severity(current: str, candidate: str) -> str:
    if SEVERITY_RANK.get(candidate, 0) > SEVERITY_RANK.get(current, 0):
        return candidate
    return current


def _append_evidence(evidence: list[dict], item: dict) -> None:
    key = (
        item.get("source"),
        item.get("type"),
        item.get("rule_id"),
        item.get("action"),
    )
    for existing in evidence:
        if (
            existing.get("source") == key[0]
            and existing.get("type") == key[1]
            and existing.get("rule_id") == key[2]
            and existing.get("action") == key[3]
        ):
            return
    evidence.append(item)


def _evidence_rank(item: dict) -> int:
    role = (item.get("role") or "").lower()
    if role in {"patient_education", "supporting"}:
        return 100
    source = (item.get("source") or "").lower()
    if "medlineplus" in source or "medline plus" in source:
        return 90
    for key, rank in EVIDENCE_SOURCE_RANK.items():
        if key in source:
            return rank
    return 10


def _sort_evidence(evidence: list[dict]) -> list[dict]:
    return sorted(
        evidence,
        key=lambda item: (_evidence_rank(item), item.get("source") or ""),
    )


def _evidence_labels(evidence: list[dict]) -> list[str]:
    labels: list[str] = []
    seen: set[str] = set()
    for item in _sort_evidence(evidence):
        label = item.get("source") or "Clinical rule"
        if label not in seen:
            seen.add(label)
            labels.append(label)
    return labels


def _renal_issue_type(adjustment: dict) -> str:
    action = (adjustment.get("action") or "").lower()
    if action in {"contraindicated", "avoid"}:
        return "renal_impairment"
    if adjustment.get("family") in {"renal", "dialysis"}:
        return "renal_impairment"
    return "renal_dose_adjustment"


def _is_unusable_renal_guidance(text: str | None) -> bool:
    return not is_usable_renal_dose_guidance(text)


def _renal_finding(adjustment: dict, renal_function: dict | None) -> str:
    how = clean_clinical_text(
        adjustment.get("how_to_adjust") or adjustment.get("recommendation"),
    )
    if how and not _is_unusable_renal_guidance(how):
        return how
    action = adjustment.get("action") or "adjust"
    return f"Renal dosing action: {action}."


def _clean_recommendation_text(text: str) -> str:
    return clean_clinical_text(text)


def _looks_like_raw_label_text(text: str) -> bool:
    if not text:
        return True
    upper = text.upper()
    if upper.startswith(("CONTRAINDICATIONS", "WARNINGS", "BOXED WARNING")):
        return True
    return len(text) > 100 and text.isupper()


def _clinical_recommendation(
    entry: dict,
    renal_function: dict | None,
    *,
    raw_name: str | None = None,
) -> str:
    raw = _clean_recommendation_text(entry.get("recommendation") or entry.get("summary") or "")
    display = raw_name or _title_case_medication(entry.get("medication") or "")

    if raw and not _looks_like_raw_label_text(raw):
        return raw

    if _looks_like_raw_label_text(raw):
        return f"Review {display} before continuing."

    return raw or f"Review {display} before continuing."


def _interaction_partner(finding: dict) -> str | None:
    for item in finding.get("evidence") or []:
        if item.get("type") == "interaction" and item.get("action"):
            return _normalize(item["action"])
    reason = finding.get("clinical_reason") or finding.get("reason") or ""
    if reason.lower().startswith("interacts with "):
        return _normalize(reason[15:])
    return None


def _reason_for_contraindication(entry: dict, renal_function: dict | None) -> str:
    condition = entry.get("matched_condition") or ""
    if condition in {"severe_renal_impairment", "renal_impairment"}:
        egfr = (renal_function or {}).get("egfr")
        if egfr is not None:
            return f"eGFR {egfr:g}"
    return TRIGGER_DISPLAY.get(condition, condition.replace("_", " ").title())


def _renal_adjustment_headline(
    adjustment: dict,
    issue_type: str,
    *,
    egfr: float | None = None,
) -> str | None:
    severity = (adjustment.get("severity") or "").lower()
    action = (adjustment.get("action") or "").lower()
    dose_band_action = action in {"reduce_dose", "limit_dose", "monitor", "adjust"}
    if egfr is not None and egfr >= 30 and dose_band_action:
        return "Renal dose adjustment"
    if action in {"contraindicated", "avoid", "discontinue", "do_not_use"}:
        if egfr is None or egfr < 30:
            return "Contraindicated"
        if dose_band_action:
            return "Renal dose adjustment"
    if severity == "high" and (egfr is None or egfr < 30):
        return "Contraindicated"
    if issue_type == "renal_dose_adjustment":
        return "Renal dose adjustment"
    if dose_band_action:
        return "Renal dose adjustment"
    return None


def _renal_dedup_key(issue_type: str, egfr: float | None) -> str:
    canonical = _canonical_finding_type(issue_type)
    if egfr is not None and egfr >= 30 and canonical in {
        "renal_impairment", "renal_dose_adjustment",
    }:
        return "renal_care"
    return canonical


def _cap_renal_severity(adjustment: dict, egfr: float | None) -> str:
    severity = adjustment.get("severity", "moderate")
    action = (adjustment.get("action") or "").lower()
    if egfr is not None and 30 <= egfr < 45:
        if action in {"reduce_dose", "limit_dose", "monitor", "adjust"}:
            return "moderate"
    return severity


def _headline_for_finding(finding_type: str, severity: str, *, allergy_caution: bool = False) -> str:
    if finding_type == "allergy_caution" or allergy_caution:
        return "Use with caution"
    if finding_type == "allergy_conflict":
        return "Allergy conflict"
    if finding_type == "interaction":
        return "Interaction"
    if finding_type == "renal_dose_adjustment":
        return "Renal dose adjustment"
    if severity == "high":
        return "Contraindicated"
    if finding_type in {"renal_impairment", "severe_renal_impairment"}:
        return "Renal safety concern"
    if finding_type == "contraindication":
        return "Safety concern"
    return "Safety concern"


def _priority_for_severity(severity: str, *, caution: bool = False) -> str:
    if caution:
        return "moderate"
    if severity in {"high"}:
        return "high"
    if severity in {"moderate", "needs_review"}:
        return "moderate"
    return "low"


def _build_issue_id(
    medication: str,
    finding_type: str,
    dedup_key: str,
    clinical_reason: str = "",
) -> str:
    med_token = re.sub(r"[^A-Z0-9]", "_", _normalize(medication).split()[0].upper()).strip("_")
    med_token = med_token or "MED"
    key_token = re.sub(r"[^A-Z0-9]", "_", dedup_key.upper()).strip("_")

    if finding_type == "renal_impairment":
        egfr_match = re.search(r"egfr\s*(\d+(?:\.\d+)?)", clinical_reason or "", re.I)
        if egfr_match:
            egfr_token = egfr_match.group(1).replace(".", "_")
            return f"RENAL_{med_token}_EGFR_{egfr_token}"
        return f"RENAL_{med_token}_EGFR_LT30"

    if finding_type == "allergy_conflict":
        return f"ALLERGY_{med_token}_{key_token}"[:80]

    if finding_type == "allergy_caution":
        return f"CAUTION_{med_token}_{key_token}"[:80]

    if finding_type == "interaction":
        return f"INTERACTION_{med_token}_{key_token}"[:80]

    if finding_type in {"contraindication", "pregnancy", "anuria"} or key_token in {
        "PREGNANCY", "ANURIA", "CONTRAINDICATION",
    }:
        return f"CONTRA_{med_token}_{key_token}"[:80]

    return f"{finding_type.upper()}_{med_token}_{key_token}"[:80]


def _reference_url_from_evidence(evidence: list[dict]) -> str | None:
    for item in evidence or []:
        if item.get("reference_url"):
            return item["reference_url"]
    return None


def _interaction_pair_label(
    entry: dict,
    primary: str,
    partner: str,
    lookup: dict[str, str],
    meta: dict[str, dict],
) -> str:
    if entry.get("pair_label"):
        label = entry["pair_label"]
        generic_classes = {
            "Statin", "ACE inhibitor", "ARB", "Beta blocker", "Biguanide",
            "Thiazide diuretic", "Loop diuretic", "Anticoagulant", "TMP-SMX",
            "Sulfonamide antibiotic",
        }
        parts = [part.strip() for part in label.split("+")]
        if not any(part in generic_classes for part in parts):
            return label

    primary_key = _resolve_canonical_key(primary, lookup)
    partner_key = _resolve_canonical_key(partner, lookup)
    primary_display = (
        meta.get(primary_key, {}).get("display_name")
        or _title_case_medication(primary)
    )
    partner_display = (
        meta.get(partner_key, {}).get("display_name")
        or _title_case_medication(partner)
    )
    return f"{primary_display} + {partner_display}"


def _public_finding(finding: dict) -> dict:
    raw_excerpts = finding.get("raw_excerpts") or []
    evidence = finding.get("evidence") or []
    public = {
        "issue_id": finding["issue_id"],
        "finding_type": finding["finding_type"],
        "headline": finding["headline"],
        "clinical_reason": finding.get("clinical_reason") or "",
        "recommendation": finding.get("recommendation") or "",
        "severity": finding["severity"],
        "priority": finding["priority"],
        "evidence": evidence,
        "evidence_sources": finding["evidence_sources"],
        "excerpt_display": [
            truncate_excerpt(item) for item in raw_excerpts if truncate_excerpt(item)
        ],
    }
    reference_url = _reference_url_from_evidence(evidence)
    if reference_url:
        public["reference_url"] = reference_url
    if finding.get("pair_label"):
        public["pair_label"] = finding["pair_label"]
    if finding.get("therapeutic_alternatives"):
        public["therapeutic_alternatives"] = finding["therapeutic_alternatives"]
    if finding.get("supporting_references"):
        public["supporting_references"] = finding["supporting_references"]
    if finding.get("medlineplus_status"):
        public["medlineplus_status"] = finding["medlineplus_status"]
    if finding.get("evidence_domain"):
        public["evidence_domain"] = finding["evidence_domain"]
    if finding.get("evidence_source"):
        public["evidence_source"] = finding["evidence_source"]
    if finding.get("match_type"):
        public["match_type"] = finding["match_type"]
    if finding.get("section"):
        public["section"] = finding["section"]
    if finding.get("label_excerpt"):
        public["label_excerpt"] = finding["label_excerpt"]
    public["evidence_summary"] = clinical_evidence_summary(public)
    return public


class _MedicationBucket:
    def __init__(self, medication: str, display_name: str | None = None) -> None:
        self.medication = medication
        self.display_name = display_name or _title_case_medication(medication)
        self.overall_severity = "none"
        self.findings_map: dict[str, dict] = {}

    def upsert_finding(
        self,
        dedup_key: str,
        *,
        finding_type: str,
        headline: str | None = None,
        reason: str,
        recommendation: str,
        severity: str,
        evidence_item: dict,
        raw_excerpt: str | None = None,
        allergy_caution: bool = False,
    ) -> None:
        canonical = _canonical_finding_type(finding_type)
        if dedup_key not in self.findings_map:
            headline_value = headline or _headline_for_finding(
                canonical, severity, allergy_caution=allergy_caution,
            )
            self.findings_map[dedup_key] = {
                "issue_id": _build_issue_id(
                    self.medication, canonical, dedup_key, reason,
                ),
                "finding_type": canonical,
                "headline": headline_value,
                "clinical_reason": reason,
                "recommendation": recommendation,
                "severity": severity,
                "priority": _priority_for_severity(severity, caution=allergy_caution),
                "evidence": [],
                "raw_excerpts": [],
                "_finding_severity": severity,
                "_dedup_key": dedup_key,
            }

        finding = self.findings_map[dedup_key]
        finding["finding_type"] = canonical
        finding["severity"] = _max_severity(finding.get("severity", "none"), severity)
        finding["priority"] = _priority_for_severity(
            finding["severity"],
            caution=allergy_caution,
        )
        if SEVERITY_RANK.get(severity, 0) > SEVERITY_RANK.get(finding.get("_finding_severity", "none"), 0):
            finding["headline"] = headline or _headline_for_finding(
                canonical, finding["severity"], allergy_caution=allergy_caution,
            )
            finding["clinical_reason"] = reason
            finding["recommendation"] = recommendation
            finding["issue_id"] = _build_issue_id(
                self.medication, canonical, dedup_key, reason,
            )
            finding["_finding_severity"] = finding["severity"]
        elif not finding.get("recommendation") and recommendation:
            finding["recommendation"] = recommendation
        _append_evidence(finding["evidence"], evidence_item)
        if raw_excerpt and raw_excerpt not in finding["raw_excerpts"]:
            finding["raw_excerpts"].append(raw_excerpt)

        self.overall_severity = _max_severity(self.overall_severity, finding["severity"])


MEDICATION_TOKEN_STOPWORDS = frozenset({
    "daily", "nightly", "weekly", "bid", "tid", "qid", "qhs", "qam", "qpm", "prn",
    "tablet", "tablets", "capsule", "capsules", "caps", "inhaled", "oral", "mouth",
    "take", "pain", "units", "unit", "patch", "dose",
})


def _medication_lookup_keys(name: str) -> set[str]:
    norm = _normalize(name)
    keys = {norm}
    for token in re.split(r"[\s/+,;]+", norm):
        if len(token) < 3:
            continue
        if token.isdigit():
            continue
        if token in MEDICATION_TOKEN_STOPWORDS:
            continue
        keys.add(token)
    return keys


def _resolve_high_priority_meds(buckets: dict[str, _MedicationBucket]) -> set[str]:
    high_priority: set[str] = set()
    for key, bucket in buckets.items():
        for finding in bucket.findings_map.values():
            if finding.get("finding_type") == "interaction":
                continue
            if finding.get("priority") == "high":
                high_priority.add(key)
                high_priority.update(_medication_lookup_keys(bucket.medication))
                high_priority.update(_medication_lookup_keys(bucket.display_name))
                break
    return high_priority


def _partner_in_high_priority(partner: str | None, high_priority_meds: set[str]) -> bool:
    if not partner:
        return False
    return any(token in high_priority_meds for token in _medication_lookup_keys(partner))


def _build_medication_index(
    medications: list[dict] | None,
) -> tuple[dict[str, str], dict[str, dict]]:
    """Map label/generic/ingredient aliases to one canonical key per patient med."""
    lookup: dict[str, str] = {}
    meta: dict[str, dict] = {}
    if not medications:
        return lookup, meta

    for med in medications:
        if med.get("status") not in (None, "found"):
            continue

        generic = _normalize(med.get("generic_name") or "")
        raw = (med.get("raw_name") or "").strip()
        raw_norm = _normalize(raw)
        ingredients = [
            _normalize_medication_name(item)
            for item in (med.get("related") or {}).get("IN") or []
            if item
        ]
        canonical = ingredients[0] if ingredients else (generic or raw_norm)
        if not canonical:
            continue

        display = raw or med.get("generic_name") or _title_case_medication(canonical)
        med_key = generic or canonical
        meta[canonical] = {
            "medication": med_key,
            "display_name": display,
            "rxcui": med.get("rxcui"),
        }

        alias_keys = set(ingredients)
        alias_keys.add(canonical)
        if generic:
            alias_keys.add(generic)
        if raw_norm:
            alias_keys.add(raw_norm)
        for alias in alias_keys:
            for key in _medication_lookup_keys(alias):
                lookup[key] = canonical
            lookup[alias] = canonical

    return lookup, meta


def _resolve_canonical_key(name: str, lookup: dict[str, str]) -> str:
    norm = _normalize(name)
    if norm in lookup:
        return lookup[norm]
    for token in _medication_lookup_keys(name):
        if token in lookup:
            return lookup[token]
    return norm


def _get_bucket(
    buckets: dict[str, _MedicationBucket],
    medication: str,
    lookup: dict[str, str],
    meta: dict[str, dict],
    raw_name: str | None = None,
) -> _MedicationBucket:
    canonical = _resolve_canonical_key(medication, lookup)
    if canonical not in buckets:
        info = meta.get(canonical, {})
        buckets[canonical] = _MedicationBucket(
            info.get("medication") or medication,
            info.get("display_name") or raw_name or _title_case_medication(medication),
        )
    elif canonical in meta:
        buckets[canonical].display_name = meta[canonical]["display_name"]
        buckets[canonical].medication = meta[canonical]["medication"]
    elif raw_name:
        buckets[canonical].display_name = raw_name
    return buckets[canonical]


def build_medication_safety_report(
    contraindication_report: dict | None,
    dose_adjustment_report: dict | None,
    allergy_report: dict | None = None,
    interaction_report: dict | None = None,
    medications: list[dict] | None = None,
    patient: dict | None = None,
) -> dict:
    buckets: dict[str, _MedicationBucket] = {}
    lookup, meta = _build_medication_index(medications)
    patient_medications = medications

    renal_block = (dose_adjustment_report or {}).get("renal") or {}
    renal_function = renal_block.get("renal_function")
    egfr = (renal_function or {}).get("egfr")
    if egfr is None:
        egfr = ((patient or {}).get("labs") or {}).get("egfr")

    for entry in (contraindication_report or {}).get("contraindications") or []:
        medication = entry.get("medication") or ""
        issue_type = entry.get("matched_condition") or "contraindication"
        if issue_type == "severe_renal_impairment" and egfr is not None and egfr >= 30:
            continue
        bucket = _get_bucket(buckets, medication, lookup, meta, entry.get("raw_name"))
        reason = entry.get("trigger_display") or _reason_for_contraindication(entry, renal_function)
        if issue_type in {"severe_renal_impairment", "renal_impairment"}:
            egfr = (renal_function or {}).get("egfr")
            if egfr is not None:
                reason = f"eGFR {egfr:g}"
        recommendation = _clinical_recommendation(
            entry, renal_function, raw_name=entry.get("raw_name"),
        )
        severity = entry.get("severity", "high")
        contra_headline = "Contraindicated" if severity == "high" else None
        evidence_items = entry.get("evidence") or [{}]
        for evidence in evidence_items:
            bucket.upsert_finding(
                _renal_dedup_key(issue_type, egfr) if issue_type in {
                    "severe_renal_impairment", "renal_impairment",
                } else _canonical_finding_type(issue_type),
                finding_type=issue_type,
                headline=contra_headline,
                reason=reason,
                recommendation=recommendation,
                severity=severity,
                evidence_item={
                    "source": evidence.get("source") or entry.get("source") or "FDA label",
                    "type": evidence.get("type") or "contraindication",
                    "rule_id": evidence.get("rule_id") or entry.get("rule_id"),
                    "reference_url": evidence.get("reference_url") or entry.get("reference_url"),
                    "citation": evidence.get("citation") or (entry.get("raw_excerpts") or [None])[0],
                },
                raw_excerpt=(entry.get("raw_excerpts") or [None])[0],
            )

    for adjustment in renal_block.get("adjustments") or []:
        medication = adjustment.get("medication") or adjustment.get("matched_ingredient") or ""
        issue_type = _renal_issue_type(adjustment)
        bucket = _get_bucket(buckets, medication, lookup, meta, adjustment.get("raw_name"))
        recommendation = _renal_finding(adjustment, renal_function)
        egfr = (renal_function or {}).get("egfr")
        reason = f"eGFR {egfr:g}" if egfr is not None else "Renal impairment"
        severity = _cap_renal_severity(adjustment, egfr)
        bucket.upsert_finding(
            _renal_dedup_key(issue_type, egfr),
            finding_type=issue_type,
            headline=_renal_adjustment_headline(adjustment, issue_type, egfr=egfr),
            reason=reason,
            recommendation=recommendation,
            severity=severity,
            evidence_item={
                "source": adjustment.get("source") or "FDA DailyMed",
                "source_type": "label",
                "type": "renal_dose",
                "action": adjustment.get("action"),
                "rule_id": adjustment.get("rule_id"),
                "reference_url": adjustment.get("reference_url"),
                "citation": adjustment.get("how_to_adjust") or adjustment.get("recommendation"),
                "section": "dosage_and_administration",
                "evidence_excerpt": adjustment.get("label_excerpt") or adjustment.get("fda_dailymed_excerpt"),
            },
            raw_excerpt=adjustment.get("label_excerpt") or adjustment.get("fda_dailymed_excerpt"),
        )

    for entry in (allergy_report or {}).get("conflicts") or []:
        medication = entry.get("medication") or ""
        bucket = _get_bucket(buckets, medication, lookup, meta, entry.get("raw_name"))
        primary_source = entry.get("source") or "FDA DailyMed SPL"
        if "openfda" in primary_source.lower():
            primary_source = "FDA DailyMed"
        # Prefer DailyMed label excerpt as primary when identity matched but
        # hypersensitivity / CI text is also available. Never treat the
        # post-emit evidence list as an excerpt string.
        primary_excerpt = entry.get("label_excerpt")
        if not isinstance(primary_excerpt, str) or not primary_excerpt.strip():
            evidence_field = entry.get("evidence")
            primary_excerpt = evidence_field if isinstance(evidence_field, str) else None
        if primary_excerpt and "rxnorm" in primary_source.lower():
            primary_source = "FDA DailyMed SPL"
        bucket.upsert_finding(
            "allergy_conflict",
            finding_type="allergy_conflict",
            reason=entry.get("allergy") or "Documented allergy",
            recommendation=entry.get("recommendation") or "Review allergy cross-reactivity.",
            severity=entry.get("severity", "high"),
            evidence_item={
                "source": primary_source,
                "source_type": "label",
                "type": entry.get("match_type") or "allergy",
                "reference_url": entry.get("reference_url"),
                "citation": primary_excerpt or entry.get("recommendation"),
                "section": entry.get("section"),
                "evidence_excerpt": primary_excerpt,
                "role": "primary",
            },
            raw_excerpt=primary_excerpt,
        )
        finding = bucket.findings_map["allergy_conflict"]
        finding["evidence_domain"] = entry.get("evidence_domain") or "Medication Safety"
        finding["evidence_source"] = "DailyMed"
        finding["match_type"] = entry.get("match_type") or "allergy_conflict"
        if entry.get("section"):
            finding["section"] = entry["section"]
        if primary_excerpt:
            finding["label_excerpt"] = primary_excerpt
        if entry.get("medlineplus_status"):
            finding["medlineplus_status"] = entry["medlineplus_status"]
        identity = entry.get("identity_mechanism")
        if identity and "dailymed" in primary_source.lower():
            _append_evidence(finding["evidence"], {
                "source": "RxNorm ingredient identity",
                "source_type": "curated",
                "type": "ingredient_identity",
                "reference_url": entry.get("reference_url"),
                "citation": (
                    f"Same-ingredient identity: allergen matches medication "
                    f"ingredient '{identity}'."
                ),
                "section": "Ingredient identity",
                "role": "mechanism",
            })
        supporting = list(entry.get("supporting_references") or [])
        if supporting:
            finding["supporting_references"] = supporting
        for ref in supporting:
            if not isinstance(ref, dict):
                continue
            ref_url = ref.get("url") or ref.get("reference_url")
            if not ref_url:
                continue
            _append_evidence(finding["evidence"], {
                "source": ref.get("source") or "MedlinePlus",
                "source_type": "retrieved",
                "type": "patient_education",
                "reference_url": ref_url,
                "citation": ref.get("title") or "Patient drug information",
                "section": ref.get("section") or "Patient drug information",
                "evidence_excerpt": ref.get("excerpt"),
                "document_title": ref.get("title"),
                "role": ref.get("role") or "patient_education",
            })

    for entry in (allergy_report or {}).get("cautions") or []:
        medication = entry.get("medication") or ""
        bucket = _get_bucket(buckets, medication, lookup, meta, entry.get("raw_name"))
        bucket.upsert_finding(
            "allergy_caution",
            finding_type="allergy_caution",
            reason=entry.get("allergy") or "Documented allergy",
            recommendation=entry.get("recommendation") or "Use with caution.",
            severity=entry.get("severity", "moderate"),
            evidence_item={
                "source": entry.get("source") or "FDA DailyMed SPL",
                "source_type": "label",
                "type": entry.get("match_type") or "allergy_caution",
                "reference_url": entry.get("reference_url"),
                "citation": entry.get("label_excerpt") or entry.get("recommendation"),
                "section": entry.get("section"),
                "evidence_excerpt": entry.get("label_excerpt") or entry.get("evidence"),
                "role": "primary",
            },
            raw_excerpt=entry.get("label_excerpt"),
            allergy_caution=True,
        )
        finding = bucket.findings_map["allergy_caution"]
        finding["severity"] = "low"
        finding["priority"] = "low"
        if entry.get("medlineplus_status"):
            finding["medlineplus_status"] = entry["medlineplus_status"]
        supporting = list(entry.get("supporting_references") or [])
        if supporting:
            finding["supporting_references"] = supporting
        for ref in supporting:
            if not isinstance(ref, dict):
                continue
            ref_url = ref.get("url") or ref.get("reference_url")
            if not ref_url:
                continue
            _append_evidence(finding["evidence"], {
                "source": ref.get("source") or "MedlinePlus",
                "source_type": "retrieved",
                "type": "patient_education",
                "reference_url": ref_url,
                "citation": ref.get("title") or "Patient drug information",
                "section": ref.get("section") or "Patient drug information",
                "evidence_excerpt": ref.get("excerpt"),
                "document_title": ref.get("title"),
                "role": ref.get("role") or "patient_education",
            })

    seen_interaction_pairs: set[tuple[str, str]] = set()
    for entry in (interaction_report or {}).get("interactions") or []:
        drug1 = entry.get("drug1") or ""
        drug2 = entry.get("drug2") or ""
        pair = tuple(sorted([
            _normalize_medication_name(drug1),
            _normalize_medication_name(drug2),
        ]))
        if not pair[0] or pair in seen_interaction_pairs:
            continue
        seen_interaction_pairs.add(pair)

        primary, partner = (
            (drug1, drug2)
            if pair[0] == _normalize_medication_name(drug1)
            else (drug2, drug1)
        )
        partner_key = _normalize_medication_name(partner)
        bucket = _get_bucket(buckets, primary, lookup, meta)
        rec_steps = entry.get("recommendation_steps") or []
        recommendation = _clean_recommendation_text(
            entry.get("recommendation") or entry.get("summary") or entry.get("risk") or "",
        ) or "Review the interaction before continuing both medications."
        if rec_steps:
            recommendation = "\n".join(rec_steps)
        dedup_key = f"interaction:{partner_key}"
        pair_label = _interaction_pair_label(entry, primary, partner, lookup, meta)
        evidence_list = entry.get("evidence") or [{
            "source": entry.get("source") or "FDA DailyMed",
            "source_type": "label",
            "type": "interaction",
            "action": partner,
            "reference_url": entry.get("reference_url"),
            "citation": entry.get("clinical_significance") or entry.get("summary"),
        }]
        primary_evidence = dict(evidence_list[0])
        if "openfda" in (primary_evidence.get("source") or "").lower():
            primary_evidence["source"] = "FDA DailyMed"
        bucket.upsert_finding(
            dedup_key,
            finding_type="interaction",
            headline=pair_label,
            reason=(
                entry.get("clinical_significance")
                or entry.get("summary")
                or f"Interacts with {partner}"
            ),
            recommendation=recommendation,
            severity=entry.get("severity", "moderate"),
            evidence_item=primary_evidence,
        )
        finding = bucket.findings_map[dedup_key]
        finding["pair_label"] = pair_label
        for evidence in evidence_list[1:]:
            _append_evidence(finding["evidence"], evidence)

    high_priority_meds = _resolve_high_priority_meds(buckets)

    medication_sections = []
    for canonical_key, bucket in buckets.items():
        findings = []
        for finding in bucket.findings_map.values():
            finding.pop("_finding_severity", None)
            if finding.get("finding_type") == "interaction":
                partner = _interaction_partner(finding)
                med_keys = {canonical_key} | _medication_lookup_keys(bucket.medication)
                both_high = bool(med_keys & high_priority_meds) and _partner_in_high_priority(
                    partner, high_priority_meds,
                )
                if both_high and finding.get("severity") in {"moderate", "low", "needs_review", "none"}:
                    continue
                if both_high:
                    finding["priority"] = "high"
                    finding["headline"] = "Interaction"
            finding["evidence"] = _sort_evidence(finding["evidence"])
            finding["evidence_sources"] = _evidence_labels(finding["evidence"])
            finding.pop("_dedup_key", None)
            attach_therapeutic_alternatives_to_finding(
                finding,
                medication=bucket.medication,
                display_name=bucket.display_name,
                medications=patient_medications,
                patient=patient,
                egfr=egfr,
            )
            findings.append(_public_finding(finding))
        findings.sort(
            key=lambda item: (
                PRIORITY_RANK.get(item.get("priority"), 0),
                SEVERITY_RANK.get(item.get("severity"), 0),
                item.get("headline") or "",
            ),
            reverse=True,
        )
        overall_priority = "low"
        for finding in findings:
            overall_priority = _max_severity(overall_priority, finding.get("priority", "low"))

        medication_sections.append({
            "medication": bucket.medication,
            "display_name": bucket.display_name,
            "overall_severity": bucket.overall_severity,
            "overall_priority": overall_priority,
            "finding_count": len(findings),
            "findings": findings,
        })

    medication_sections = [item for item in medication_sections if item["finding_count"] > 0]

    medication_sections.sort(
        key=lambda item: (
            SEVERITY_RANK.get(item.get("overall_severity"), 0),
            item.get("display_name") or "",
        ),
        reverse=True,
    )

    priority_groups = {"high": [], "moderate": [], "low": []}
    for med in medication_sections:
        med_priority = "low"
        for finding in med["findings"]:
            med_priority = _max_severity(med_priority, finding.get("priority", "low"))
        if med_priority != "low":
            priority_groups[med_priority].append(med["display_name"])

    overall = "none"
    if any(item.get("overall_severity") == "high" for item in medication_sections):
        overall = "high"
    elif any(item.get("overall_severity") == "moderate" for item in medication_sections):
        overall = "moderate"
    elif medication_sections:
        overall = "low"

    finding_count = sum(item["finding_count"] for item in medication_sections)

    return {
        "title": "Medication Safety Summary",
        "medication_count": len(medication_sections),
        "finding_count": finding_count,
        "overall_severity": overall,
        "medications": medication_sections,
        "priority_groups": priority_groups,
        "coverage_note": (
            "Each medication section merges contraindications, renal dosing, allergy, "
            "and interaction findings with deduplicated evidence."
        ),
    }


def build_safety_issue_report(
    contraindication_report: dict | None,
    dose_adjustment_report: dict | None,
    allergy_report: dict | None = None,
    interaction_report: dict | None = None,
    medications: list[dict] | None = None,
) -> dict:
    """Backward-compatible flat issue list derived from the medication-centric report."""
    med_report = build_medication_safety_report(
        contraindication_report,
        dose_adjustment_report,
        allergy_report,
        interaction_report,
        medications=medications,
    )
    issues = []
    for med in med_report["medications"]:
        for finding in med["findings"]:
            issues.append({
                "issue_id": finding["issue_id"],
                "medication": med["medication"],
                "display_name": med["display_name"],
                "issue_type": finding["finding_type"],
                "headline": finding["headline"],
                "clinical_reason": finding["clinical_reason"],
                "recommendation": finding["recommendation"],
                "severity": finding["severity"],
                "priority": finding["priority"],
                "evidence": finding["evidence"],
                "evidence_sources": finding["evidence_sources"],
                "excerpt_display": finding.get("excerpt_display") or [],
            })
            if finding.get("pair_label"):
                issues[-1]["pair_label"] = finding["pair_label"]

    return {
        "issue_count": len(issues),
        "overall_severity": med_report["overall_severity"],
        "issues": issues,
        "coverage_note": med_report["coverage_note"],
    }
