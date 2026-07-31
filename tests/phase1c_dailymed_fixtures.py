"""Shared offline DailyMed SPL fixtures for Phase 1C ingestion tests."""

from __future__ import annotations

import hashlib
from typing import Any

from backend.services.knowledge.ingestion.spl_document import GovernedSplDocument
from tests.dose_rule_fixtures import LABEL_EXCERPTS

FIXTURE_SETID = "fixture-metformin"
FIXTURE_PUBLISHED_DATE = "20240101"
FIXTURE_EFFECTIVE_TIME = "20240115"
FIXTURE_RETRIEVED_AT = "2026-07-24T23:59:59+00:00"
FIXTURE_RAW_XML = b"<spl>phase1c-offline-fixture</spl>"
FIXTURE_DOCUMENT_HASH = hashlib.sha256(FIXTURE_RAW_XML).hexdigest()
SNAPSHOT_ID = "snap_2026_08_dailymed_v1"


def fixture_section_lists() -> dict[str, list[str]]:
    text = LABEL_EXCERPTS["metformin"].strip()
    return {
        "dosage_and_administration": [text],
        "contraindications": [],
        "warnings": [],
        "use_in_specific_populations": [],
    }


def fixture_search_result(_ingredient_name: str) -> dict[str, Any]:
    return {
        "primary_match": {
            "setid": FIXTURE_SETID,
            "title": "Metformin hydrochloride tablet (offline fixture)",
            "published_date": FIXTURE_PUBLISHED_DATE,
        }
    }


def fixture_document_fetcher(
    *,
    setid: str,
    title: str | None = None,
    published_date: str | None = None,
) -> GovernedSplDocument:
    return GovernedSplDocument(
        source_id="dailymed_spl",
        setid=setid,
        title=title or "Metformin hydrochloride tablet (offline fixture)",
        published_date=published_date or FIXTURE_PUBLISHED_DATE,
        effective_time=FIXTURE_EFFECTIVE_TIME,
        retrieved_at=FIXTURE_RETRIEVED_AT,
        document_hash=FIXTURE_DOCUMENT_HASH,
        section_lists=fixture_section_lists(),
        raw_xml_bytes=FIXTURE_RAW_XML,
    )


def fixture_subject_codes() -> list[dict[str, str]]:
    return [{"system": "rxnorm", "code": "6809", "display": "metformin"}]
