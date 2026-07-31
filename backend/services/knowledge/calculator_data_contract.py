"""Calculator input contracts for governed criterion evaluation."""

from __future__ import annotations

from typing import Any

# Documents which patient demographic field supplies sex-category inputs for calculators.
# Guideline extractors must not infer these mappings — they consume calculator outputs only.
CALCULATOR_DATA_CONTRACTS: dict[str, dict[str, Any]] = {
    "cha2ds2_vasc": {
        "calculator_id": "cha2ds2_vasc",
        "sex_category_field": "patient.sex",
        "sex_category_normalization": "lowercased string; male|female|m|f",
        "sex_component_config": {
            "component_id": "female",
            "required_sex": "female",
            "min_age": 65,
            "points": 1,
            "config_source": "backend.engine_defaults.CALCULATORS.cha2ds2_vasc.components",
        },
        "score_output_field": "risk_calculators.cha2ds2_vasc.score",
        "eligibility_expression_binding": {
            "factType": "demographic",
            "code": "sex",
            "description": (
                "Sex-specific guideline thresholds compare against the same patient.sex field "
                "used by the CHA2DS2-VASc calculator component scoring."
            ),
        },
    },
}


def get_calculator_data_contract(calculator_id: str) -> dict[str, Any] | None:
    return CALCULATOR_DATA_CONTRACTS.get(calculator_id)
