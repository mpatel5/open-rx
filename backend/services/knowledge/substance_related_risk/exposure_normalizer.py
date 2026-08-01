"""Normalize patient medications and reported substances into comparable exposures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.services.clinical.allergy_detection import _get_ingredients, _normalize


def _fold(value: str | None) -> str:
    return _normalize(value).replace("-", " ")


@dataclass(frozen=True)
class NormalizedExposure:
    exposure_id: str
    exposure_type: str
    label: str
    rxnorm_codes: frozenset[str] = field(default_factory=frozenset)
    ingredient_names: frozenset[str] = field(default_factory=frozenset)
    rxclass_names: frozenset[str] = field(default_factory=frozenset)
    substance_codes: frozenset[str] = field(default_factory=frozenset)
    source_record: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "exposure_id": self.exposure_id,
            "exposure_type": self.exposure_type,
            "label": self.label,
            "rxnorm_codes": sorted(self.rxnorm_codes),
            "ingredient_names": sorted(self.ingredient_names),
            "rxclass_names": sorted(self.rxclass_names),
            "substance_codes": sorted(self.substance_codes),
        }


def _medication_exposure(med: dict[str, Any], index: int) -> NormalizedExposure | None:
    if med.get("status") not in {None, "found"}:
        return None
    label = str(med.get("generic_name") or med.get("raw_name") or "").strip()
    if not label:
        return None
    ingredients = {_fold(item) for item in _get_ingredients(med) if item}
    rxclass_names = {
        _fold(item)
        for item in (med.get("rxclass_names") or med.get("related_concepts") or [])
        if item
    }
    rxcui = str(med.get("rxcui") or "").strip()
    rxnorm_codes = {rxcui} if rxcui else set()
    for code in med.get("rxnorm_codes") or []:
        if code:
            rxnorm_codes.add(str(code))
    return NormalizedExposure(
        exposure_id=f"medication:{index}:{_fold(label)}",
        exposure_type="medication",
        label=label,
        rxnorm_codes=frozenset(rxnorm_codes),
        ingredient_names=frozenset(ingredients or {_fold(label)}),
        rxclass_names=frozenset(rxclass_names),
        source_record=med,
    )


def _substance_exposure(record: dict[str, Any], index: int) -> NormalizedExposure | None:
    label = str(record.get("name") or record.get("display") or record.get("substance") or "").strip()
    if not label:
        return None
    codes = {
        str(item.get("code") or item)
        for item in record.get("codes") or []
        if item
    }
    if record.get("code"):
        codes.add(str(record["code"]))
    return NormalizedExposure(
        exposure_id=f"substance:{index}:{_fold(label)}",
        exposure_type="substance",
        label=label,
        ingredient_names=frozenset({_fold(label)}),
        substance_codes=frozenset(codes),
        source_record=record,
    )


def normalize_exposures(
    *,
    medications: list[dict[str, Any]] | None = None,
    patient: dict[str, Any] | None = None,
) -> list[NormalizedExposure]:
    exposures: list[NormalizedExposure] = []
    for index, med in enumerate(medications or []):
        if not isinstance(med, dict):
            continue
        normalized = _medication_exposure(med, index)
        if normalized is not None:
            exposures.append(normalized)

    patient = patient or {}
    substance_records = list(patient.get("substances") or patient.get("substance_use") or [])
    for index, record in enumerate(substance_records):
        if isinstance(record, str):
            record = {"name": record}
        if not isinstance(record, dict):
            continue
        normalized = _substance_exposure(record, index)
        if normalized is not None:
            exposures.append(normalized)
    return exposures
