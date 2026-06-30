#!/usr/bin/env python3
"""Validate evidence metadata on all curated JSON rule catalogs."""

from __future__ import annotations

import sys

from backend.reference_db import (
    load_assessment_gaps_catalog,
    load_catalog_blob,
    load_class_overview_interactions_catalog,
    load_contraindication_critical_catalog,
    load_curated_drug_interactions_catalog,
    load_deprescribing_rules_catalog,
    load_geriatric_safety_rules_catalog,
    load_guideline_optimizer_rules_catalog,
    load_lactation_rules_catalog,
    load_pregnancy_dose_rules_catalog,
)
from backend.services.reports.evidence_metadata import (
    build_evidence_metadata,
    resolve_rule_evidence,
    validate_curated_catalog_rules,
    validate_evidence_metadata,
)


def validate_assessment_gaps_catalog(catalog: dict) -> list[str]:
    errors: list[str] = []
    defaults = catalog.get("evidence_defaults") or {}
    for gap in catalog.get("gaps") or []:
        gap_id = gap.get("gap_id") or "unknown"
        merged = {**defaults, **{k: v for k, v in gap.items() if k in {
            "source", "reference_url", "citation", "last_reviewed", "evidence_level",
        }}}
        if gap.get("reason") and not merged.get("citation"):
            merged["citation"] = gap["reason"]
        metadata = build_evidence_metadata({"evidence_metadata": merged, "source": merged.get("source")})
        errors.extend(validate_evidence_metadata(metadata, finding_id=gap_id))
    return errors


def validate_curated_interaction_pairs(catalog: dict) -> list[str]:
    errors: list[str] = []
    defaults = catalog.get("evidence_defaults") or {}
    for pair in catalog.get("pairs") or []:
        pair_id = pair.get("pair_id") or "unknown"
        merged = resolve_rule_evidence(pair, catalog)
        metadata = build_evidence_metadata({"evidence_metadata": merged, "source": merged.get("source")})
        errors.extend(validate_evidence_metadata(metadata, finding_id=pair_id))
        if not pair.get("mechanism") and not pair.get("clinical_effect"):
            errors.append(f"{pair_id}: missing mechanism and clinical_effect")
        if not pair.get("management") and not pair.get("recommendation"):
            errors.append(f"{pair_id}: missing management")
    if not defaults and not catalog.get("pairs"):
        errors.append("curated_drug_interactions: empty catalog")
    return errors


CATALOG_LOADERS = [
    ("critical_contraindications", load_contraindication_critical_catalog),
    ("curated_drug_interactions", load_curated_drug_interactions_catalog),
    ("class_overview_interactions", load_class_overview_interactions_catalog),
    ("lactation_rules", load_lactation_rules_catalog),
    ("pregnancy_dose_rules", load_pregnancy_dose_rules_catalog),
    ("deprescribing_rules", load_deprescribing_rules_catalog),
    ("geriatric_safety_rules", load_geriatric_safety_rules_catalog),
    ("guideline_optimizer_rules", load_guideline_optimizer_rules_catalog),
    ("clinical_dose_overrides", lambda: load_catalog_blob("clinical_dose_overrides")),
    ("assessment_gaps", load_assessment_gaps_catalog),
]


def main() -> int:
    failed = False
    for name, loader in CATALOG_LOADERS:
        catalog = loader()
        if name == "assessment_gaps":
            errors = validate_assessment_gaps_catalog(catalog)
        elif name in {"curated_drug_interactions", "class_overview_interactions"}:
            errors = validate_curated_interaction_pairs(catalog)
        else:
            errors = validate_curated_catalog_rules(catalog)
        if errors:
            failed = True
            print(f"{name}:")
            for error in errors:
                print(f"  - {error}")
        else:
            print(f"{name}: ok")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
