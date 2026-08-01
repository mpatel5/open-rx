"""Resolve governed entity groups against normalized exposures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.services.knowledge.medication_concept_matcher import regimen_has_qualifying_medication_concepts
from backend.services.knowledge.substance_related_risk.exposure_normalizer import NormalizedExposure


@dataclass
class TerminologyRegistry:
    entity_groups: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def from_snapshot_records(cls, records: tuple[dict[str, Any], ...] | list[dict[str, Any]]) -> TerminologyRegistry:
        groups: dict[str, dict[str, Any]] = {}
        for record in records:
            group_id = str(record.get("entity_group_id") or record.get("id") or "").strip()
            if group_id:
                groups[group_id] = record
        return cls(entity_groups=groups)

    def resolve_group(self, entity_group_ref: str) -> dict[str, Any] | None:
        return self.entity_groups.get(entity_group_ref)

    def group_member_concepts(self, entity_group_ref: str) -> list[dict[str, Any]]:
        group = self.resolve_group(entity_group_ref)
        if not group:
            return []
        members = group.get("members") or []
        concepts: list[dict[str, Any]] = []
        for member in members:
            if not isinstance(member, dict):
                continue
            concept: dict[str, Any] = {}
            system = str(member.get("system") or "").lower()
            code = str(member.get("code") or "").strip()
            display = str(member.get("display") or "").strip()
            if system in {"rxnorm", "rxnorm_ingredient"} and code:
                concept.setdefault("rxnormCodes", []).append({"code": code, "display": display or code})
            if system in {"rxnorm_ingredient", "ingredient"} and display:
                concept.setdefault("rxnormIngredients", []).append(display)
            if system == "rxclass" and display:
                concept.setdefault("rxclassNames", []).append(display)
            if system in {"substance", "snomed", "medrt"} and code:
                concept.setdefault("substanceCodes", []).append(code)
            if system in {"substance", "snomed", "medrt"} and display:
                concept.setdefault("substanceNames", []).append(display)
            if concept:
                concepts.append(concept)
        return concepts

    def exposure_matches_group(
        self,
        exposure: NormalizedExposure,
        entity_group_ref: str,
    ) -> bool:
        group = self.resolve_group(entity_group_ref)
        if not group:
            return False
        concepts = self.group_member_concepts(entity_group_ref)
        if not concepts:
            return False

        if exposure.exposure_type == "medication":
            return regimen_has_qualifying_medication_concepts(
                [exposure.source_record],
                concepts,
            )

        for concept in concepts:
            substance_codes = {str(item) for item in concept.get("substanceCodes") or []}
            if substance_codes and substance_codes.intersection(exposure.substance_codes):
                return True
            substance_names = {_fold_name(item) for item in concept.get("substanceNames") or []}
            ingredient_names = {_fold_name(item) for item in concept.get("rxnormIngredients") or []}
            exposure_name = _fold_name(exposure.label)
            if substance_names and exposure_name in substance_names:
                return True
            if ingredient_names and exposure_name in ingredient_names:
                return True
            if ingredient_names and ingredient_names.intersection(exposure.ingredient_names):
                return True
        return False

    def matched_exposures_for_group(
        self,
        exposures: list[NormalizedExposure],
        entity_group_ref: str,
    ) -> list[NormalizedExposure]:
        matched = [
            exposure
            for exposure in exposures
            if self.exposure_matches_group(exposure, entity_group_ref)
        ]
        return dedupe_exposures_by_identity(matched)


def _fold_name(value: str | None) -> str:
    return str(value or "").strip().lower().replace("-", " ")


def _exposure_identity_key(exposure: NormalizedExposure) -> str:
    if exposure.exposure_type != "medication":
        return exposure.exposure_id
    return "|".join(
        [
            "medication",
            "|".join(sorted(exposure.ingredient_names)),
            "|".join(sorted(exposure.rxclass_names)),
            "|".join(sorted(exposure.rxnorm_codes)),
        ]
    )


def dedupe_exposures_by_identity(
    exposures: list[NormalizedExposure],
) -> list[NormalizedExposure]:
    seen: set[str] = set()
    unique: list[NormalizedExposure] = []
    for exposure in exposures:
        key = _exposure_identity_key(exposure)
        if key in seen:
            continue
        seen.add(key)
        unique.append(exposure)
    return unique
