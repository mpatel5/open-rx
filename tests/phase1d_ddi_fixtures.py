"""Shared offline DailyMed SPL fixtures for Phase 1D dual-label DDI tests."""

from __future__ import annotations

import hashlib
from typing import Any

from backend.services.knowledge.ingestion.spl_document import GovernedSplDocument

WARFARIN_SETID = "fixture-warfarin"
IBUPROFEN_SETID = "fixture-ibuprofen"
SNAPSHOT_ID = "snap_2026_08_dailymed_ddi_v1"
FIXTURE_RETRIEVED_AT = "2026-07-24T23:59:59+00:00"

WARFARIN_DRUG_INTERACTIONS = (
    "Concomitant use of drugs that affect hemostasis, including NSAIDs "
    "such as ibuprofen, increases the risk of bleeding in patients receiving warfarin."
)
IBUPROFEN_DRUG_INTERACTIONS = (
    "Concomitant use of warfarin increases bleeding risk when combined with ibuprofen."
)

WARFARIN_RAW_XML = b"<spl>phase1d-warfarin-offline-fixture</spl>"
IBUPROFEN_RAW_XML = b"<spl>phase1d-ibuprofen-offline-fixture</spl>"


def warfarin_subject_codes() -> list[dict[str, str]]:
    return [{"system": "rxnorm", "code": "11289", "display": "warfarin"}]


def nsaid_object_codes() -> list[dict[str, str]]:
    return [
        {"system": "rxnorm", "code": "5640", "display": "ibuprofen"},
        {"system": "rxnorm", "code": "7258", "display": "naproxen"},
        {"system": "rxnorm", "code": "35827", "display": "ketorolac"},
        {"system": "rxnorm", "code": "5781", "display": "indomethacin"},
        {"system": "rxnorm", "code": "3355", "display": "diclofenac"},
        {"system": "rxnorm", "code": "41493", "display": "meloxicam"},
        {"system": "rxnorm", "code": "140587", "display": "celecoxib"},
    ]


def subject_interactant_tokens() -> list[str]:
    return [
        "ibuprofen",
        "naproxen",
        "ketorolac",
        "indomethacin",
        "diclofenac",
        "meloxicam",
        "celecoxib",
        "nsaid",
        "nsaids",
    ]


def object_interactant_tokens() -> list[str]:
    return ["warfarin"]


def fixture_search_result(ingredient_name: str) -> dict[str, Any]:
    normalized = ingredient_name.strip().lower()
    if normalized == "warfarin":
        return {
            "primary_match": {
                "setid": WARFARIN_SETID,
                "title": "Warfarin sodium tablet (offline fixture)",
                "published_date": "20240101",
            }
        }
    if normalized == "ibuprofen":
        return {
            "primary_match": {
                "setid": IBUPROFEN_SETID,
                "title": "Ibuprofen tablet (offline fixture)",
                "published_date": "20240102",
            }
        }
    raise ValueError(f"No fixture SPL match for ingredient {ingredient_name!r}.")


def fixture_subject_document_fetcher(
    *,
    setid: str,
    title: str | None = None,
    published_date: str | None = None,
) -> GovernedSplDocument:
    return GovernedSplDocument(
        source_id="dailymed_spl",
        setid=setid,
        title=title or "Warfarin sodium tablet (offline fixture)",
        published_date=published_date or "20240101",
        effective_time="20240115",
        retrieved_at=FIXTURE_RETRIEVED_AT,
        document_hash=hashlib.sha256(WARFARIN_RAW_XML).hexdigest(),
        section_lists={
            "drug_interactions": [WARFARIN_DRUG_INTERACTIONS],
            "warnings": ["Monitor INR when warfarin is combined with other drugs."],
        },
        raw_xml_bytes=WARFARIN_RAW_XML,
    )


def fixture_object_document_fetcher(
    *,
    setid: str,
    title: str | None = None,
    published_date: str | None = None,
) -> GovernedSplDocument:
    return GovernedSplDocument(
        source_id="dailymed_spl",
        setid=setid,
        title=title or "Ibuprofen tablet (offline fixture)",
        published_date=published_date or "20240102",
        effective_time="20240116",
        retrieved_at=FIXTURE_RETRIEVED_AT,
        document_hash=hashlib.sha256(IBUPROFEN_RAW_XML).hexdigest(),
        section_lists={
            "drug_interactions": [IBUPROFEN_DRUG_INTERACTIONS],
        },
        raw_xml_bytes=IBUPROFEN_RAW_XML,
    )
