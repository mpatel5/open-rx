"""Layered report structure — UI-ready sections with canonical object references."""

from __future__ import annotations

LAYER_EXECUTIVE = "executive_summary"
LAYER_MEDICATION_REVIEW = "medication_review"
LAYER_ACTION_ITEMS = "action_items"
LAYER_DETAILS = "details"
LAYER_EVIDENCE = "evidence"
LAYER_APPENDIX = "appendix"

REPORT_LAYERS: tuple[dict, ...] = (
    {
        "id": LAYER_EXECUTIVE,
        "title": "Executive Summary",
        "description": "Patient context, MOS™, and clinical headline.",
        "default_visible": True,
    },
    {
        "id": LAYER_MEDICATION_REVIEW,
        "title": "Medication Review",
        "description": "One disposition per medication.",
        "default_visible": True,
    },
    {
        "id": LAYER_ACTION_ITEMS,
        "title": "Action Items",
        "description": "Dashboard and open tasks — references canonical REC objects.",
        "default_visible": True,
    },
    {
        "id": LAYER_DETAILS,
        "title": "Details",
        "description": "Full registry, regimen, monitoring, preventive care, and cost.",
        "default_visible": False,
    },
    {
        "id": LAYER_EVIDENCE,
        "title": "Evidence",
        "description": "Interaction catalog and expected outcomes.",
        "default_visible": False,
    },
    {
        "id": LAYER_APPENDIX,
        "title": "Appendix",
        "description": "Methodology, simulators, and supporting reference material.",
        "default_visible": False,
    },
)

SUMMARY_LAYER_IDS = {LAYER_EXECUTIVE, LAYER_MEDICATION_REVIEW, LAYER_ACTION_ITEMS}
STANDARD_LAYER_IDS = SUMMARY_LAYER_IDS | {LAYER_DETAILS, LAYER_EVIDENCE}
FULL_LAYER_IDS = {layer["id"] for layer in REPORT_LAYERS}

DETAIL_LEVEL_LAYERS = {
    "summary": SUMMARY_LAYER_IDS,
    "standard": STANDARD_LAYER_IDS,
    "full": FULL_LAYER_IDS,
}


def layers_for_detail_level(detail_level: str) -> set[str]:
    return DETAIL_LEVEL_LAYERS.get(detail_level, FULL_LAYER_IDS)


def format_layer_banner(layer: dict) -> list[str]:
    title = layer.get("title") or "Section"
    rule = "━" * max(len(title) + 8, 40)
    lines = ["", rule, f"  {title.upper()}", rule, ""]
    description = layer.get("description")
    if description:
        lines.append(description)
        lines.append("")
    return lines


def _open_recommendation_ids(registry: dict | None) -> list[str]:
    from backend.services.reports.recommendation_lifecycle import normalize_status

    ids: list[str] = []
    for rec in (registry or {}).get("all_recommendations") or []:
        if normalize_status(rec.get("status")) in {"open", "in_progress"}:
            rec_id = rec.get("id")
            if rec_id:
                ids.append(rec_id)
    return ids


def build_report_layers(
    *,
    registry: dict | None = None,
    clinical_payload: dict | None = None,
) -> dict:
    """Describe report layers and canonical references for UI consumers."""
    registry = registry or {}
    payload = clinical_payload or {}
    dispositions = payload.get("medication_dispositions") or registry.get("medication_dispositions") or []
    disposition_tokens = [item.get("medication_token") for item in dispositions if item.get("medication_token")]
    disposition_rec_ids = [
        item.get("recommendation_id")
        for item in dispositions
        if item.get("recommendation_id")
    ]
    open_ids = _open_recommendation_ids(registry)

    layer_refs = {
        LAYER_EXECUTIVE: {
            "mos": "clinical_payload.mos",
            "executive_summary": "executive_summary",
        },
        LAYER_MEDICATION_REVIEW: {
            "medication_dispositions": "clinical_payload.medication_dispositions",
            "medication_tokens": disposition_tokens,
            "recommendation_ids": disposition_rec_ids,
        },
        LAYER_ACTION_ITEMS: {
            "action_dashboard": "action_dashboard",
            "task_management": "clinical_payload.task_management",
            "recommendation_ids": open_ids,
            "canonical_source": "clinical_payload.recommendation_index",
        },
        LAYER_DETAILS: {
            "recommendation_registry": "recommendation_registry",
            "canonical_source": "clinical_payload.recommendation_index",
            "recommended_regimen": "recommended_regimen",
            "preventive_care_report": "preventive_care_report",
            "cost_optimization_report": "cost_optimization_report",
        },
        LAYER_EVIDENCE: {
            "interaction_catalog": "medication_optimization_plan.interaction_catalog",
            "expected_clinical_outcomes": "expected_clinical_outcomes",
        },
        LAYER_APPENDIX: {
            "optimization_report": "optimization_report",
            "score_simulations": "score_simulations",
        },
    }

    return {
        "layers": [
            {
                **layer,
                "refs": layer_refs.get(layer["id"], {}),
            }
            for layer in REPORT_LAYERS
        ],
        "canonical_recommendations": "clinical_payload.recommendation_index",
        "detail_levels": {
            "summary": sorted(SUMMARY_LAYER_IDS),
            "standard": sorted(STANDARD_LAYER_IDS),
            "full": sorted(FULL_LAYER_IDS),
        },
    }
