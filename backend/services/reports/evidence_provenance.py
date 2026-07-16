"""Rich evidence provenance, quality stars, and weighted recommendation confidence."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from backend.services.reports.clinical_text import (
    clean_clinical_text,
    summarize_supporting_excerpt,
    truncate_excerpt,
)
from backend.services.reports.evidence_metadata import evidence_hierarchy_label

# Authority weights for recommendation confidence (not averaged equally).
_AUTHORITY_WEIGHT: dict[str, float] = {
    "fda_dailymed": 1.00,
    "society_guideline": 1.00,
    "lexicomp_validated": 0.90,
    "clinicalkey_class_overview": 0.85,
    "beers_deprescribing": 0.85,
    "clinical_dose_override": 0.75,
    "openrx_structured_rule": 0.72,
    "therapeutic_alternative": 0.65,
    "allergy_crosswalk": 0.60,
    "pubmed": 0.72,
    "derived_clinical_logic": 0.55,
    "internal_heuristic": 0.40,
}

_EVIDENCE_KIND_META: dict[str, dict[str, Any]] = {
    "fda_dailymed": {
        "display_name": "FDA DailyMed",
        "tier": "FDA labeling",
        "stars": 5,
        "implementation": None,
        "clinician_visible": True,
    },
    "society_guideline": {
        "display_name": "Society guideline",
        "tier": "Society guideline",
        "stars": 5,
        "implementation": None,
        "clinician_visible": True,
    },
    "clinicalkey_class_overview": {
        "display_name": "ClinicalKey class overview",
        "tier": "Clinical reference",
        "stars": 4,
        "implementation": "OpenRx structured clinical rule",
        # Authoring provenance only — shippable UI must not cite ClinicalKey.
        "clinician_visible": False,
    },
    "lexicomp_validated": {
        "display_name": "Lexicomp/ClinicalKey-validated clinical rule",
        "tier": "Reference-validated rule",
        "stars": 4,
        "implementation": "OpenRx structured clinical rule",
        "clinician_visible": False,
    },
    "beers_deprescribing": {
        "display_name": "Beers/STOPP-inspired geriatric catalog",
        "tier": "Clinical reference",
        "stars": 4,
        "implementation": "OpenRx structured clinical rule",
        "clinician_visible": True,
    },
    "clinical_dose_override": {
        "display_name": "Clinical dose override",
        "tier": "Clinical reference",
        "stars": 4,
        "implementation": "OpenRx structured clinical rule",
        "clinician_visible": True,
    },
    "openrx_structured_rule": {
        "display_name": "OpenRx structured clinical rule",
        "tier": "OpenRx structured clinical rule",
        "stars": 4,
        "implementation": "OpenRx structured clinical rule",
        "clinician_visible": False,
    },
    "therapeutic_alternative": {
        "display_name": "Therapeutic alternative rule",
        "tier": "OpenRx structured clinical rule",
        "stars": 3,
        "implementation": "OpenRx structured clinical rule",
        "clinician_visible": True,
    },
    "allergy_crosswalk": {
        "display_name": "Allergy safety crosswalk",
        "tier": "OpenRx structured clinical rule",
        "stars": 3,
        "implementation": "OpenRx structured clinical rule",
        "clinician_visible": True,
    },
    "pubmed": {
        "display_name": "PubMed",
        "tier": "Systematic review",
        "stars": 3,
        "implementation": None,
        "clinician_visible": True,
    },
    "derived_clinical_logic": {
        "display_name": "Derived clinical logic",
        "tier": "OpenRx structured clinical rule",
        "stars": 3,
        "implementation": "OpenRx structured clinical rule",
        "clinician_visible": False,
    },
    "internal_heuristic": {
        "display_name": "Derived clinical logic",
        "tier": "Internal heuristic",
        "stars": 2,
        "implementation": "OpenRx structured clinical rule",
        "clinician_visible": False,
    },
}

_IMPLEMENTATION_KINDS = frozenset({
    "openrx_structured_rule",
    "derived_clinical_logic",
    "internal_heuristic",
})

_REFERENCE_DERIVED_KINDS = frozenset({
    "fda_dailymed",
    "society_guideline",
    "lexicomp_validated",
    "clinicalkey_class_overview",
    "beers_deprescribing",
})

_MAX_RECOMMENDATION_CONFIDENCE = 99
_MIN_RECOMMENDATION_CONFIDENCE = 41

# Four-dimension confidence model (weighted composite, not source-count sum).
_CONFIDENCE_DIMENSION_WEIGHTS = {
    "evidence_strength": 0.28,
    "patient_specificity": 0.27,
    "source_agreement": 0.12,
    "recommendation_certainty": 0.33,
}

_EVIDENCE_STRENGTH_SCORES: dict[str, float] = {
    "fda_dailymed": 95,
    "society_guideline": 92,
    "clinicalkey_class_overview": 82,
    "lexicomp_validated": 82,
    "beers_deprescribing": 78,
    "clinical_dose_override": 75,
    "pubmed": 62,
    "therapeutic_alternative": 45,
    "allergy_crosswalk": 42,
    "openrx_structured_rule": 38,
    "derived_clinical_logic": 36,
    "internal_heuristic": 28,
}

_CERTAINTY_TIER_SCORES: dict[str, float] = {
    "contraindication": 98,
    "boxed_warning": 98,
    "critical_interaction": 97,
    "electrolyte_emergency": 97,
    "allergy_conflict": 93,
    "renal_dose_mandatory": 92,
    "duplicate_therapy": 88,
    "high_severity_interaction": 86,
    "monitoring_interaction": 65,
    "moderate_interaction": 62,
    "guideline_optimization": 55,
    "review_suggested": 52,
    "allergy_caution": 46,
    "optional_suggestion": 44,
}

_CCB_TOKENS = frozenset({"amlodipine", "nifedipine", "felodipine", "diltiazem", "verapamil"})
_PPI_TOKENS = frozenset({"omeprazole", "esomeprazole", "pantoprazole", "lansoprazole"})
_STATIN_TOKENS = frozenset({"atorvastatin", "simvastatin", "rosuvastatin", "pravastatin", "lovastatin"})
_ANTICOAG_TOKENS = frozenset({"warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban"})
_NSAID_TOKENS = frozenset({"ibuprofen", "naproxen", "ketorolac", "diclofenac", "meloxicam"})

_DEFINITIVE_CRITICAL_PAIRS = frozenset({
    frozenset({"warfarin", "ibuprofen"}),
    frozenset({"warfarin", "naproxen"}),
    frozenset({"warfarin", "aspirin"}),
    frozenset({"apixaban", "ibuprofen"}),
    frozenset({"apixaban", "aspirin"}),
    frozenset({"aspirin", "ibuprofen"}),
})

_CONFIDENCE_LABEL_BANDS = (
    (95, "Very High"),
    (80, "High"),
    (70, "Moderate"),
    (50, "Low"),
    (0, "Very Low"),
)
_EXCERPT_MAX = 170
_TABLE_NOISE_RE = re.compile(r"table\s+\d+\s*:", re.I)

_SECTION_LABELS = {
    "drug_interactions": "Drug Interactions",
    "contraindications": "Contraindications",
    "boxed_warning": "Boxed Warning",
    "warnings_and_cautions": "Warnings and Precautions",
    "dosage_and_administration": "Dosage and Administration",
    "use_in_specific_populations": "Use in Specific Populations",
}


def confidence_label_from_percent(percent: float | int | None) -> str:
    """Map percent to label: 95+ VH, 80-94 H, 70-79 M, 50-69 L, <50 VL."""
    if percent is None:
        return "Moderate"
    value = float(percent)
    for minimum, label in _CONFIDENCE_LABEL_BANDS:
        if value >= minimum:
            return label
    return "Very Low"


def _pair_token_set(pair_drugs: tuple[str, ...] | None) -> frozenset[str]:
    return frozenset({
        (drug or "").lower().split()[0]
        for drug in (pair_drugs or ())
        if drug
    })


_RAAS_TOKENS = frozenset({"lisinopril", "enalapril", "ramipril", "benazepril", "spironolactone", "eplerenone"})


def dedupe_strings(values: list[str] | None) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for value in values or []:
        token = re.sub(r"\s+", " ", (value or "").strip())
        if not token:
            continue
        key = re.sub(r"\(.*?\)", "", token).strip().lower()
        key = key.split()[0] if key else token.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(token)
    return cleaned


def hierarchy_stars(weight: int) -> str:
    weight = max(1, min(5, int(weight or 2)))
    return "★" * weight + "☆" * (5 - weight)


def _humanize_section(section: str | None) -> str | None:
    if not section:
        return None
    key = section.strip().lower().replace(" ", "_")
    if key in _SECTION_LABELS:
        return _SECTION_LABELS[key]
    return section.replace("_", " ").strip().title()


def _format_freshness_date(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.strftime("%B %Y")
    except ValueError:
        pass
    match = re.search(r"(\d{4})-(\d{2})", text)
    if match:
        year, month = int(match.group(1)), int(match.group(2))
        return datetime(year, month, 1).strftime("%B %Y")
    if re.fullmatch(r"\d{4}", text):
        return text
    return text


def _freshness_label(kind: str) -> str:
    if kind == "fda_dailymed":
        return "Updated"
    if kind in {"clinicalkey_class_overview", "lexicomp_validated", "beers_deprescribing"}:
        return "Reviewed"
    if kind == "society_guideline":
        return "Guideline"
    return "Updated"


def _reference_blob(item: dict) -> str:
    parts = [
        item.get("source") or "",
        item.get("citation") or "",
        item.get("reference_url") or "",
        item.get("evidence_excerpt") or "",
        item.get("derived_from") or "",
    ]
    return " ".join(str(part) for part in parts if part).lower()


def _derive_reference_kind(item: dict) -> str | None:
    blob = _reference_blob(item)
    if "class overview" in blob or "clinicalkey" in blob:
        return "clinicalkey_class_overview"
    if any(token in blob for token in ("dailymed", "openfda", "fda label", "fda spl")):
        return "fda_dailymed"
    if any(token in blob for token in ("lexicomp", "uptodate", "pharmacist-curated")):
        return "lexicomp_validated"
    if any(token in blob for token in ("acc", "aha", "ada", "kdigo", "standards of care", "guideline")):
        return "society_guideline"
    if any(token in blob for token in ("beers", "stopp", "ags")):
        return "beers_deprescribing"
    return None


def _infer_evidence_kind(item: dict) -> str:
    source = (item.get("source") or "").lower()
    source_type = (item.get("source_type") or "").lower()
    match_type = (item.get("type") or item.get("match_type") or "").lower()
    catalog_id = (item.get("catalog_id") or "").lower()

    if match_type.startswith("class_overview") or "class_overview" in catalog_id:
        return "clinicalkey_class_overview"
    if "class overview" in source or "clinicalkey" in source:
        return "clinicalkey_class_overview"

    if any(token in source for token in ("dailymed", "openfda", "fda label", "fda renal", "fda spl")):
        return "fda_dailymed"
    if source_type == "label" and "curated" not in source:
        return "fda_dailymed"
    if "fda" in source and "curated" not in source and match_type in {
        "label_contraindication",
        "label_hypersensitivity",
        "interaction",
        "openfda_label",
    }:
        return "fda_dailymed"

    if match_type == "deprescribing_rule" or any(token in source for token in ("beers", "stopp", "ags")):
        return "beers_deprescribing"
    if match_type in {"sulfonamide_ingredient", "sulfonamide_class"} or "allergy" in catalog_id:
        return "allergy_crosswalk"
    if "therapeutic_alternative" in catalog_id or match_type == "therapeutic_alternative":
        return "therapeutic_alternative"
    if match_type in {"renal_dose", "hepatic_dose", "geriatric_label", "pregnancy_dose_rule"}:
        return "clinical_dose_override"
    if "dose override" in source or "clinical_dose" in catalog_id:
        return "clinical_dose_override"

    if "lexicomp" in source or "pharmacist-curated" in source or "uptodate" in source:
        return "lexicomp_validated"
    if match_type == "curated_ddi" or "curated_drug_interactions" in catalog_id:
        return "lexicomp_validated"

    if match_type == "duplicate_therapy":
        if "statin" in _reference_blob(item) or "hmg-coa" in _reference_blob(item):
            return "clinicalkey_class_overview"
        return "derived_clinical_logic"

    if any(token in source for token in ("acc", "aha", "kdigo", "ada", "standards of care", "anticoagulation")):
        return "society_guideline"
    if source_type == "guideline" or "guideline" in source:
        return "society_guideline"
    if match_type == "guideline_optimizer_rule":
        return "society_guideline"

    if "pubmed" in source or (source_type == "retrieved" and "lactmed" not in source and "mothertobaby" not in source):
        return "pubmed"

    if any(token in source for token in ("duplicate therapy detection", "clinical synthesis", "derived clinical")):
        return "derived_clinical_logic"
    if "internal" in source or "heuristic" in source:
        return "internal_heuristic"

    if match_type == "curated_rule" or "curated" in source:
        derived = _derive_reference_kind(item)
        return derived or "openrx_structured_rule"
    if source_type == "curated":
        derived = _derive_reference_kind(item)
        return derived or "openrx_structured_rule"

    derived = _derive_reference_kind(item)
    if derived:
        return derived
    return "internal_heuristic"


_STRUCTURED_RULE_MARKERS = frozenset({
    "curated_rule",
    "class_overview_safety",
    "class_overview_dosing_flag",
    "class_overview_therapeutic",
    "duplicate_therapy",
    "deprescribing_rule",
    "guideline_optimizer_rule",
    "curated_ddi",
})


def _is_structured_implementation(item: dict) -> bool:
    match_type = (item.get("type") or item.get("match_type") or "").lower()
    if match_type in _STRUCTURED_RULE_MARKERS:
        return True
    if item.get("source_type") == "curated" and _derive_reference_kind(item):
        return True
    return "openrx" in (item.get("source") or "").lower()


def classify_evidence_item(item: dict) -> dict:
    raw_kind = _infer_evidence_kind(item)
    kind = raw_kind
    meta = dict(_EVIDENCE_KIND_META.get(kind, _EVIDENCE_KIND_META["internal_heuristic"]))
    source = (item.get("source") or "").strip()

    if _is_structured_implementation(item) or kind in _IMPLEMENTATION_KINDS or kind == "openrx_structured_rule":
        derived = _derive_reference_kind(item)
        if derived in _REFERENCE_DERIVED_KINDS:
            kind = derived
            meta = dict(_EVIDENCE_KIND_META[kind])
        meta["implementation"] = "OpenRx structured clinical rule"

    display = meta["display_name"]
    if kind == "clinicalkey_class_overview":
        if source.lower().startswith("class overview"):
            class_name = source.split("(", 1)[-1].rstrip(")").strip()
            if class_name and class_name != source:
                display = f"ClinicalKey class overview ({class_name})"
        elif "hmg-coa" in _reference_blob(item) or "statin" in _reference_blob(item):
            display = "ClinicalKey class overview (HMG-CoA Reductase Inhibitors)"
    elif kind == "society_guideline" and source:
        display = source
    elif kind == "fda_dailymed":
        display = "FDA DailyMed"
    elif kind == "lexicomp_validated" and "pharmacist" in source.lower():
        display = "Lexicomp/ClinicalKey-validated clinical rule"

    authority = _AUTHORITY_WEIGHT.get(kind, _AUTHORITY_WEIGHT["openrx_structured_rule"])
    stars = meta.get("stars") or evidence_hierarchy_label(meta["tier"]).get("weight", 3)

    return {
        "kind": kind,
        "display_name": display,
        "authority_weight": authority,
        "stars": hierarchy_stars(stars),
        "tier": meta["tier"],
        "implementation": meta.get("implementation"),
        "source_type_label": _source_type_label(kind),
        "clinician_visible": meta.get("clinician_visible", True),
        "freshness_label": _freshness_label(kind),
        "freshness_date": _format_freshness_date(
            item.get("last_reviewed") or item.get("last_updated") or item.get("retrieved_at")
        ),
    }


def _source_type_label(kind: str) -> str | None:
    if kind == "fda_dailymed":
        return "Official drug labeling"
    if kind in {"clinicalkey_class_overview", "beers_deprescribing"}:
        return "Licensed clinical reference"
    if kind == "lexicomp_validated":
        return "Reference-validated clinical rule"
    if kind in {"openrx_structured_rule", "therapeutic_alternative", "allergy_crosswalk", "clinical_dose_override"}:
        return "Structured clinical rule"
    if kind == "society_guideline":
        return "Society guideline"
    return None


def _source_family(item: dict) -> str:
    return classify_evidence_item(item)["kind"]


def _display_source(item: dict) -> str:
    return classify_evidence_item(item)["display_name"]


def _hierarchy_for_item(item: dict) -> dict:
    classified = classify_evidence_item(item)
    meta = evidence_hierarchy_label(classified["tier"], source_type=item.get("source_type"))
    meta["stars"] = classified["stars"]
    meta["implementation"] = classified.get("implementation")
    return meta


def _excerpt_key(item: dict) -> str:
    excerpt = (
        item.get("evidence_excerpt")
        or item.get("citation")
        or item.get("excerpt_display")
        or item.get("summary")
        or ""
    )
    return _clean_retrieved_excerpt(str(excerpt))[:80].lower()


def _collapse_evidence_items(evidence: list[dict] | None) -> dict:
    """Separate primary evidence sources from OpenRx implementation layers."""
    primary: list[dict] = []
    implementation: str | None = None
    detail_by_excerpt: dict[str, dict] = {}
    seen_primary: set[str] = set()

    for item in evidence or []:
        classified = classify_evidence_item(item)
        kind = classified["kind"]
        raw_kind = _infer_evidence_kind(item)
        has_excerpt = bool(_excerpt_key(item))

        if classified.get("implementation"):
            implementation = classified["implementation"]

        is_hidden_impl = raw_kind in _IMPLEMENTATION_KINDS and not classified.get("clinician_visible", True)
        skip_primary = is_hidden_impl or (classified.get("implementation") and kind in seen_primary)

        if not skip_primary and kind not in seen_primary:
            seen_primary.add(kind)
            primary.append({**classified, "item": item})

        if has_excerpt:
            key = _excerpt_key(item)
            existing = detail_by_excerpt.get(key)
            if not existing:
                detail_by_excerpt[key] = item
                continue
            existing_rank = _AUTHORITY_WEIGHT.get(classify_evidence_item(existing)["kind"], 0)
            current_rank = _AUTHORITY_WEIGHT.get(kind, 0)
            if current_rank > existing_rank:
                detail_by_excerpt[key] = item

    return {
        "primary": primary,
        "implementation": implementation,
        "detail_items": list(detail_by_excerpt.values()),
    }


def _unique_classified(evidence: list[dict] | None) -> list[dict]:
    collapsed = _collapse_evidence_items(evidence)
    return [entry for entry in collapsed["primary"]]


def _build_source_quality_list(evidence: list[dict] | None) -> list[dict]:
    collapsed = _collapse_evidence_items(evidence)
    sources: list[dict] = []
    for entry in collapsed["primary"]:
        sources.append({
            "name": entry["display_name"],
            "family": entry["kind"],
            "stars": entry["stars"],
            "tier": entry.get("tier"),
            "implementation": collapsed.get("implementation"),
            "source_type_label": entry.get("source_type_label"),
            "freshness_label": entry.get("freshness_label"),
            "freshness_date": entry.get("freshness_date"),
        })
    return sources


def infer_clinical_impact(
    *,
    certainty_tier: str | None = None,
    pair_drugs: tuple[str, str] | None = None,
    patient: dict | None = None,
) -> str:
    """Clinical impact: definitive vs monitoring — separates urgency from confidence."""
    tier = certainty_tier or ""
    pair_tokens = _pair_token_set(pair_drugs)

    if tier in {"contraindication", "boxed_warning", "electrolyte_emergency"}:
        return "definitive"
    if tier == "critical_interaction" and pair_tokens in _DEFINITIVE_CRITICAL_PAIRS:
        return "definitive"
    if tier == "duplicate_therapy":
        return "significant"
    if tier in {"renal_dose_mandatory", "allergy_conflict"}:
        return "significant"
    if pair_tokens & _ANTICOAG_TOKENS and pair_tokens & (
        _CCB_TOKENS | _PPI_TOKENS | _STATIN_TOKENS
    ):
        return "monitoring"
    if tier == "monitoring_interaction":
        return "monitoring"
    if tier in {"high_severity_interaction", "moderate_interaction"}:
        return "significant"
    return "monitoring"


def infer_clinical_urgency(
    *,
    certainty_tier: str | None = None,
    clinical_impact: str | None = None,
    pair_drugs: tuple[str, str] | None = None,
) -> str:
    """When to act: Immediate, Soon, Routine, or Monitor."""
    tier = certainty_tier or ""
    impact = clinical_impact or ""

    if impact == "definitive" or tier in {"electrolyte_emergency", "contraindication", "boxed_warning"}:
        return "Immediate"
    if tier == "critical_interaction" and impact == "definitive":
        return "Immediate"
    if tier in {"duplicate_therapy", "renal_dose_mandatory", "allergy_conflict"}:
        return "Soon"
    if impact == "monitoring" or tier == "monitoring_interaction":
        return "Routine"
    if tier in {"high_severity_interaction", "moderate_interaction", "guideline_optimization"}:
        return "Routine"
    return "Monitor"


def infer_recommendation_certainty_tier(
    *,
    finding_type: str | None = None,
    severity: str | None = None,
    severity_group: str | None = None,
    recommendation: str | None = None,
    pair_drugs: tuple[str, str] | None = None,
    patient: dict | None = None,
) -> str:
    """How definitive the recommendation is — contraindication vs optional suggestion."""
    finding_type = (finding_type or "").lower()
    severity_l = (severity or "").lower()
    group_l = (severity_group or "").lower()
    rec_l = (recommendation or "").lower()

    if finding_type == "contraindication":
        return "contraindication"
    if finding_type == "allergy_conflict":
        return "allergy_conflict"
    if finding_type == "allergy_caution":
        return "allergy_caution"
    if finding_type == "duplicate_therapy":
        return "duplicate_therapy"
    if finding_type in {"renal_impairment", "renal_dose_adjustment"}:
        return "renal_dose_mandatory"

    pair_tokens = _pair_token_set(pair_drugs)
    labs = (patient or {}).get("labs") or {}
    potassium = labs.get("potassium")
    if (
        pair_tokens & _RAAS_TOKENS
        and len(pair_tokens & _RAAS_TOKENS) >= 2
        and potassium is not None
        and float(potassium) >= 5.0
    ):
        return "electrolyte_emergency"

    if pair_tokens in _DEFINITIVE_CRITICAL_PAIRS:
        return "critical_interaction"

    if pair_tokens & _ANTICOAG_TOKENS and pair_tokens & (_CCB_TOKENS | _PPI_TOKENS | _STATIN_TOKENS):
        return "monitoring_interaction"

    if group_l == "critical" and finding_type == "duplicate_therapy":
        return "duplicate_therapy"

    if any(term in rec_l for term in ("avoid", "do not", "contraindicated", "discontinue", "stop")):
        if pair_tokens in _DEFINITIVE_CRITICAL_PAIRS:
            return "critical_interaction"
        if finding_type == "interaction":
            return "high_severity_interaction"

    if finding_type == "interaction":
        if severity_l in {"high", "major"} or group_l in {"high", "major"}:
            return "high_severity_interaction"
        return "moderate_interaction"

    if finding_type in {"guideline_gap", "guideline_optimization"}:
        return "guideline_optimization"

    return "review_suggested"


def build_confidence_patient_context(
    patient: dict | None,
    *,
    finding_type: str | None = None,
    severity: str | None = None,
    severity_group: str | None = None,
    pair_drugs: tuple[str, str] | None = None,
    recommendation: str | None = None,
    active_generics: set[str] | None = None,
) -> dict:
    """Build patient context for the four-dimension confidence model."""
    ctx: dict[str, Any] = {}
    if patient:
        ctx["labs"] = patient.get("labs") or {}
        ctx["conditions"] = patient.get("conditions") or []
        ctx["age"] = patient.get("age")
        ctx["allergies"] = patient.get("allergies") or []
    if active_generics:
        ctx["active_generics"] = sorted(active_generics)
    if finding_type:
        ctx["finding_types"] = [finding_type]
    if severity:
        ctx["severity"] = severity
    if severity_group:
        ctx["severity_group"] = severity_group
    if pair_drugs:
        ctx["pair_drugs"] = pair_drugs
    ctx["recommendation_certainty"] = infer_recommendation_certainty_tier(
        finding_type=finding_type,
        severity=severity,
        severity_group=severity_group,
        recommendation=recommendation,
        pair_drugs=pair_drugs,
        patient=patient,
    )
    ctx["clinical_impact"] = infer_clinical_impact(
        certainty_tier=ctx["recommendation_certainty"],
        pair_drugs=pair_drugs,
        patient=patient,
    )
    ctx["clinical_urgency"] = infer_clinical_urgency(
        certainty_tier=ctx["recommendation_certainty"],
        clinical_impact=ctx["clinical_impact"],
        pair_drugs=pair_drugs,
    )
    return ctx


def _dimension_evidence_strength(classified: list[dict]) -> tuple[float, list[str]]:
    if not classified:
        return 50.0, []

    scores = [_EVIDENCE_STRENGTH_SCORES.get(entry["kind"], 35) for entry in classified]
    primary = max(scores)
    high_count = sum(1 for value in scores if value >= 80)
    bonus = min(6.0, (high_count - 1) * 3.0) if high_count > 1 else 0.0

    rationale: list[str] = []
    kinds = {entry["kind"] for entry in classified}
    if "fda_dailymed" in kinds:
        rationale.append("FDA labeling")
    if "society_guideline" in kinds:
        rationale.append("Society guideline")
    if kinds & {"clinicalkey_class_overview", "lexicomp_validated"}:
        rationale.append("Clinical reference validation")
    if "pubmed" in kinds and not rationale:
        rationale.append("Published literature")

    return min(100.0, primary + bonus), rationale


def _dimension_patient_specificity(patient_context: dict | None) -> tuple[float, list[str]]:
    if not patient_context:
        return 45.0, []

    score = 38.0
    rationale: list[str] = []

    labs = patient_context.get("labs") or {}
    if any(labs.get(key) is not None for key in ("egfr", "creatinine", "potassium", "inr", "crcl")):
        score += 28.0
        rationale.append("Patient laboratory values")

    if patient_context.get("conditions"):
        score += 15.0
        rationale.append("Patient diagnosis")

    active = set(patient_context.get("active_generics") or [])
    pair_drugs = patient_context.get("pair_drugs") or ()
    if pair_drugs and active:
        pair_tokens = {(drug or "").lower().split()[0] for drug in pair_drugs if drug}
        if pair_tokens & active:
            score += 22.0
            rationale.append("Medications on current regimen")

    if (patient_context.get("recommendation_certainty") == "duplicate_therapy"):
        active = set(patient_context.get("active_generics") or [])
        pair_drugs = patient_context.get("pair_drugs") or ()
        pair_tokens = {(drug or "").lower().split()[0] for drug in pair_drugs if drug}
        if len(pair_tokens & active) >= 2:
            score = max(score, 74.0)
            if "Duplicate therapy on current regimen" not in rationale:
                rationale.append("Duplicate therapy on current regimen")

    allergies = patient_context.get("allergies") or []
    certainty = patient_context.get("recommendation_certainty") or ""
    if allergies and certainty in {"allergy_conflict", "allergy_caution"}:
        score += 14.0
        rationale.append("Documented allergy")

    if patient_context.get("age") is not None and int(patient_context["age"]) >= 65:
        score += 5.0

    return min(100.0, score), rationale


def _dimension_source_agreement(classified: list[dict]) -> tuple[float, list[str]]:
    kinds = {entry["kind"] for entry in classified}
    high_tier = kinds & {
        "fda_dailymed", "society_guideline", "clinicalkey_class_overview", "lexicomp_validated",
    }
    rationale: list[str] = []

    if len(high_tier) >= 2:
        rationale.extend(["Multiple independent sources", "Guideline agreement"])
        return 94.0, rationale
    if len(kinds) >= 2:
        rationale.append("Multiple independent sources")
        return 80.0, rationale
    if len(high_tier) == 1:
        return 68.0, rationale
    return 52.0, rationale


def _dimension_recommendation_certainty(patient_context: dict | None) -> tuple[float, list[str]]:
    tier = (patient_context or {}).get("recommendation_certainty") or "review_suggested"
    score = _CERTAINTY_TIER_SCORES.get(tier, 50.0)
    rationale: list[str] = []
    if tier in {"contraindication", "boxed_warning", "critical_interaction", "electrolyte_emergency"}:
        rationale.append("Definitive clinical action")
    elif tier == "duplicate_therapy":
        rationale.append("Clear therapeutic duplication")
    elif tier == "renal_dose_mandatory":
        rationale.append("Mandatory dose adjustment")
    return score, rationale


def _merge_confidence_rationale(*rationale_lists: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for items in rationale_lists:
        for item in items:
            key = item.strip().lower()
            if key and key not in seen:
                seen.add(key)
                merged.append(item)
    return merged


def compute_evidence_certainty(evidence: list[dict] | None) -> str:
    """Literature strength only — independent of patient-specific fit."""
    classified = _unique_classified(evidence)
    if not classified:
        return "Moderate certainty"

    weights = sorted((entry["authority_weight"] for entry in classified), reverse=True)
    primary = weights[0]
    high_authority_count = sum(
        1 for entry in classified if entry["authority_weight"] >= 0.85
    )

    if primary >= 0.95 and high_authority_count >= 2:
        return "High certainty"
    if primary >= 0.95:
        return "High certainty"
    if primary >= 0.72 and len(classified) >= 2:
        return "Moderate certainty"
    if primary >= 0.72:
        return "Moderate certainty"
    return "Low certainty"


def compute_recommendation_confidence(
    evidence: list[dict] | None,
    *,
    patient_context: dict | None = None,
    has_conflict: bool = False,
) -> dict:
    """Four-dimension confidence: evidence, patient fit, agreement, and action certainty."""
    classified = _unique_classified(evidence)
    if not classified:
        return {
            "percent": None,
            "label": "Moderate",
            "agreeing_sources": [],
            "rationale": [],
            "dimensions": {},
            "factors": {},
        }

    evidence_score, evidence_rationale = _dimension_evidence_strength(classified)
    patient_score, patient_rationale = _dimension_patient_specificity(patient_context)
    agreement_score, agreement_rationale = _dimension_source_agreement(classified)
    certainty_score, certainty_rationale = _dimension_recommendation_certainty(patient_context)

    dimensions = {
        "evidence_strength": round(evidence_score, 1),
        "patient_specificity": round(patient_score, 1),
        "source_agreement": round(agreement_score, 1),
        "recommendation_certainty": round(certainty_score, 1),
    }

    tier = (patient_context or {}).get("recommendation_certainty") or ""
    weights = dict(_CONFIDENCE_DIMENSION_WEIGHTS)
    if tier in {
        "contraindication",
        "boxed_warning",
        "critical_interaction",
        "electrolyte_emergency",
        "allergy_conflict",
        "renal_dose_mandatory",
    }:
        weights = {
            "evidence_strength": 0.25,
            "patient_specificity": 0.28,
            "source_agreement": 0.10,
            "recommendation_certainty": 0.37,
        }

    percent = round(sum(
        dimensions[key] * weights[key]
        for key in dimensions
    ))

    if has_conflict:
        percent = max(_MIN_RECOMMENDATION_CONFIDENCE, percent - 20)
    else:
        for item in evidence or []:
            if item.get("conflicts_with") or item.get("conflicting"):
                percent = max(_MIN_RECOMMENDATION_CONFIDENCE, percent - 20)
                break

    percent = min(_MAX_RECOMMENDATION_CONFIDENCE, max(_MIN_RECOMMENDATION_CONFIDENCE, percent))

    if (
        (
            tier in {
                "contraindication",
                "boxed_warning",
                "electrolyte_emergency",
                "allergy_conflict",
                "renal_dose_mandatory",
            }
            or (
                tier == "critical_interaction"
                and (patient_context or {}).get("clinical_impact") == "definitive"
            )
        )
        and dimensions["evidence_strength"] >= 85
        and dimensions["patient_specificity"] >= 75
    ):
        percent = max(percent, 96)
    rationale = _merge_confidence_rationale(
        evidence_rationale,
        patient_rationale,
        agreement_rationale,
        certainty_rationale,
    )

    return {
        "percent": percent,
        "label": confidence_label_from_percent(percent),
        "agreeing_sources": [entry["display_name"] for entry in classified],
        "rationale": rationale,
        "dimensions": dimensions,
        "certainty_tier": (patient_context or {}).get("recommendation_certainty"),
        "clinical_impact": (patient_context or {}).get("clinical_impact"),
        "clinical_urgency": (patient_context or {}).get("clinical_urgency"),
        "factors": dimensions,
    }


def compute_agreement_confidence(
    evidence: list[dict] | None,
    *,
    patient_context: dict | None = None,
    has_conflict: bool = False,
) -> dict:
    """Backward-compatible alias."""
    return compute_recommendation_confidence(
        evidence,
        patient_context=patient_context,
        has_conflict=has_conflict,
    )


def build_evidence_summary(
    evidence: list[dict] | None,
    *,
    patient_context: dict | None = None,
    has_conflict: bool = False,
) -> dict:
    collapsed = _collapse_evidence_items(evidence)
    sources = _build_source_quality_list(evidence)
    recommendation = compute_recommendation_confidence(
        evidence,
        patient_context=patient_context,
        has_conflict=has_conflict,
    )
    return {
        "sources": sources,
        "implementation": collapsed.get("implementation"),
        "agreement_percent": recommendation.get("percent"),
        "agreement_label": recommendation.get("label"),
        "factors": recommendation.get("factors"),
    }


def enrich_evidence_for_display(evidence: list[dict] | None) -> list[dict]:
    """Attach clinician summary and raw SPL excerpt for future expand/collapse UI."""
    enriched: list[dict] = []
    for item in evidence or []:
        row = dict(item)
        raw = (
            item.get("evidence_excerpt")
            or item.get("citation")
            or item.get("excerpt_display")
            or item.get("summary")
        )
        if raw:
            row["raw_excerpt"] = clean_clinical_text(str(raw))
            classified = classify_evidence_item(item)
            summary = _clean_retrieved_excerpt(str(raw))
            prefix = _excerpt_source_prefix({**item, **classified})
            row["clinician_summary"] = f"{prefix}{summary}" if summary else row["raw_excerpt"]
        enriched.append(row)
    return enriched


def _excerpt_source_prefix(item: dict) -> str:
    source = (item.get("source") or "").lower()
    kind = item.get("kind") or ""
    if "fda" in source or "dailymed" in source or kind == "fda_dailymed":
        return "FDA labeling: "
    if "lexicomp" in source or "clinicalkey" in source or kind in {
        "lexicomp_validated",
        "clinicalkey_class_overview",
    }:
        # Authoring provenance only — never ship aggregator names in UI text.
        return "Clinical reference: "
    if item.get("source_type") == "guideline" or "guideline" in source:
        return "Guideline: "
    return ""


def _clean_retrieved_excerpt(text: str | None) -> str:
    return summarize_supporting_excerpt(text, max_length=_EXCERPT_MAX)


def format_evidence_summary_lines(summary: dict) -> list[str]:
    lines = ["Evidence Summary", ""]
    for source in summary.get("sources") or []:
        lines.append(f"{source['name']}")
        lines.append(source.get("stars") or "★★★☆☆")
        if source.get("source_type_label"):
            lines.append(f"Source type: {source['source_type_label']}")
        if source.get("freshness_date"):
            label = source.get("freshness_label") or "Updated"
            lines.append(f"{label}: {source['freshness_date']}")
        lines.append("")

    if summary.get("implementation"):
        lines.append(f"Implementation: {summary['implementation']}")
        lines.append("")

    percent = summary.get("agreement_percent")
    if percent is not None:
        lines.append(f"Evidence agreement: {percent:g}%")
        lines.append("")

    return lines


def format_single_evidence(
    item: dict,
    *,
    include_excerpt: bool = True,
    include_implementation: bool = False,
) -> list[str]:
    """Evidence quality block — stars, source type, and provenance; no confidence percent."""
    classified = classify_evidence_item(item)
    if not classified.get("clinician_visible", True) and _derive_reference_kind(item):
        return []

    if not classified.get("clinician_visible", True):
        return []

    lines = [f"Evidence: {classified['stars']} {classified['display_name']}"]

    if classified.get("source_type_label"):
        lines.append(f"Source type: {classified['source_type_label']}")
    if include_implementation and classified.get("implementation"):
        lines.append(f"Implementation: {classified['implementation']}")

    section = _humanize_section(item.get("section") or item.get("label_section"))
    if section:
        lines.append(f"Section: {section}")

    recommendation_ref = (
        item.get("recommendation_ref")
        or item.get("guideline_ref")
        or item.get("recommendation_id")
    )
    if recommendation_ref:
        lines.append(f"Recommendation: {recommendation_ref}")

    grade = item.get("evidence_grade") or item.get("evidence_level")
    if grade:
        pretty = str(grade).replace("_", " ").title()
        if pretty.lower().startswith("grade"):
            lines.append(f"Evidence {pretty}")
        else:
            lines.append(f"Evidence grade: {pretty}")

    freshness = classified.get("freshness_date")
    if freshness:
        lines.append(f"{classified.get('freshness_label') or 'Updated'}: {freshness}")

    if include_excerpt:
        excerpt = (
            item.get("evidence_excerpt")
            or item.get("citation")
            or item.get("excerpt_display")
            or item.get("summary")
        )
        if excerpt:
            raw_text = clean_clinical_text(str(excerpt))
            cleaned = _clean_retrieved_excerpt(str(excerpt))
            prefix = _excerpt_source_prefix({**item, **classified})
            display = f"{prefix}{cleaned}" if cleaned else raw_text
            lines.append(display)
            if raw_text and cleaned and raw_text != cleaned:
                item.setdefault("_raw_excerpt_available", True)

    return lines


def format_recommendation_confidence_lines(
    evidence: list[dict] | None,
    *,
    patient_context: dict | None = None,
    has_conflict: bool = False,
) -> list[str]:
    recommendation = compute_recommendation_confidence(
        evidence,
        patient_context=patient_context,
        has_conflict=has_conflict,
    )
    if recommendation.get("percent") is None:
        return []
    lines = [
        "Recommendation Confidence",
        f"{recommendation['percent']:g}%",
        recommendation["label"],
    ]
    urgency = recommendation.get("clinical_urgency")
    if urgency:
        lines.append(f"Clinical urgency: {urgency}")
    rationale = recommendation.get("rationale") or []
    if rationale:
        lines.append("Confidence based on:")
        for item in rationale:
            lines.append(f"  ✓ {item}")
    lines.append("")
    return lines


def _merge_evidence_sources(evidence: list[dict] | None) -> list[dict]:
    """Merge duplicate sources (e.g. multiple FDA DailyMed excerpts) into one citation."""
    grouped: dict[str, dict] = {}
    for item in enrich_evidence_for_display(evidence):
        classified = classify_evidence_item(item)
        if not classified.get("clinician_visible", True):
            continue
        name = classified["display_name"]
        bucket = grouped.setdefault(name, {
            "stars": classified["stars"],
            "name": name,
            "sections": [],
            "summary": None,
        })
        section = _humanize_section(item.get("section") or item.get("label_section"))
        if section and section not in bucket["sections"]:
            bucket["sections"].append(section)
        summary = item.get("clinician_summary")
        if summary and not bucket["summary"]:
            bucket["summary"] = summary
    return list(grouped.values())


def format_evidence_concise(
    evidence: list[dict] | None,
    *,
    include_confidence: bool = True,
    patient_context: dict | None = None,
) -> list[str]:
    """Merged source citations for main report narrative; raw text stays in JSON."""
    if not evidence:
        return []

    lines: list[str] = []
    for source in _merge_evidence_sources(evidence):
        lines.append(f"{source['stars']} {source['name']}")
        if source["sections"]:
            lines.append("Sections:")
            for section in source["sections"]:
                lines.append(f"  • {section}")
        if source["summary"]:
            lines.append(source["summary"])

    if include_confidence:
        confidence_lines = format_recommendation_confidence_lines(
            evidence,
            patient_context=patient_context,
        )
        if confidence_lines:
            if lines:
                lines.append("")
            lines.extend(confidence_lines)

    while lines and lines[-1] == "":
        lines.pop()
    return lines


def format_evidence_provenance(
    evidence: list[dict] | None,
    *,
    include_summary: bool = True,
    include_excerpts: bool = True,
    include_confidence: bool = False,
    patient_context: dict | None = None,
    has_conflict: bool = False,
) -> list[str]:
    if not evidence:
        return []

    collapsed = _collapse_evidence_items(evidence)
    summary = build_evidence_summary(
        evidence,
        patient_context=patient_context,
        has_conflict=has_conflict,
    )
    lines: list[str] = []

    if include_summary:
        lines.extend(format_evidence_summary_lines(summary))
        if lines and lines[-1] != "":
            lines.append("")

    for item in collapsed["detail_items"]:
        block = format_single_evidence(
            item,
            include_excerpt=include_excerpts,
            include_implementation=False,
        )
        if block:
            lines.extend(block)
            lines.append("")

    if include_confidence:
        lines.extend(format_recommendation_confidence_lines(
            evidence,
            patient_context=patient_context,
            has_conflict=has_conflict,
        ))

    while lines and lines[-1] == "":
        lines.pop()
    return lines
