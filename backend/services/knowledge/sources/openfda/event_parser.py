"""Normalize openFDA drug event reports without clinical interpretation."""

from __future__ import annotations

from typing import Any


def normalize_event_record(record: dict[str, Any]) -> dict[str, Any]:
    patient = record.get("patient") or {}
    drugs = patient.get("drug") or []
    reactions = patient.get("reaction") or []
    return {
        "case_identifier": str(record.get("safetyreportid") or record.get("primaryid") or ""),
        "reported_drugs": [
            {
                "medicinal_product": drug.get("medicinalproduct"),
                "active_substance": drug.get("activesubstance"),
                "indication": drug.get("drugindication"),
            }
            for drug in drugs
            if isinstance(drug, dict)
        ],
        "reported_reactions": [
            reaction.get("reactionmeddrapt")
            for reaction in reactions
            if isinstance(reaction, dict) and reaction.get("reactionmeddrapt")
        ],
        "serious": record.get("serious"),
        "reported_outcomes": list(record.get("patientdeath") or []),
        "report_date": record.get("receivedate") or record.get("transmissiondate"),
        "reporter_type": (record.get("primarysource") or {}).get("qualification"),
        "country": (record.get("primarysource") or {}).get("reportercountry"),
        "follow_up_status": record.get("reporttype"),
    }
