"""Shared offline DailyMed SPL fixtures for Phase 1E contraindication ingestion tests."""

from __future__ import annotations

import hashlib
from typing import Any

from backend.services.knowledge.ingestion.spl_document import GovernedSplDocument

FIXTURE_SETID = "fixture-lisinopril"
FIXTURE_PUBLISHED_DATE = "20240101"
FIXTURE_EFFECTIVE_TIME = "20240115"
FIXTURE_RETRIEVED_AT = "2026-07-24T23:59:59+00:00"
FIXTURE_RAW_XML = b"<spl>phase1e-ci-offline-fixture</spl>"
FIXTURE_DOCUMENT_HASH = hashlib.sha256(FIXTURE_RAW_XML).hexdigest()
SNAPSHOT_ID = "snap_2026_08_dailymed_ci_v1"

CONTRAINDICATIONS_TEXT = (
    "Do not use lisinopril during pregnancy. "
    "Drugs that act directly on the renin-angiotensin system can cause injury and death to the developing fetus."
)


def ace_inhibitor_subject_codes() -> list[dict[str, str]]:
    return [
        {"system": "rxnorm", "code": "29046", "display": "lisinopril"},
        {"system": "rxnorm", "code": "3827", "display": "enalapril"},
        {"system": "rxnorm", "code": "35296", "display": "ramipril"},
        {"system": "rxnorm", "code": "18867", "display": "benazepril"},
        {"system": "rxnorm", "code": "1998", "display": "captopril"},
        {"system": "rxnorm", "code": "50166", "display": "fosinopril"},
        {"system": "rxnorm", "code": "35208", "display": "quinapril"},
        {"system": "rxnorm", "code": "38454", "display": "trandolapril"},
        {"system": "rxnorm", "code": "54552", "display": "perindopril"},
        {"system": "rxnorm", "code": "30131", "display": "moexipril"},
    ]


def pregnancy_condition_tokens() -> list[str]:
    return ["pregnancy", "pregnant"]


def pregnancy_applicability() -> dict[str, Any]:
    return {
        "kind": "all",
        "expressions": [
            {
                "kind": "presence",
                "factType": "demographic",
                "code": "pregnant",
                "expected": True,
            },
            {
                "kind": "not",
                "expression": {
                    "kind": "comparison",
                    "factType": "demographic",
                    "code": "age",
                    "operator": ">=",
                    "value": 55,
                },
            },
        ],
    }


def fixture_search_result(_ingredient_name: str) -> dict[str, Any]:
    return {
        "primary_match": {
            "setid": FIXTURE_SETID,
            "title": "Lisinopril tablet (offline fixture)",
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
        title=title or "Lisinopril tablet (offline fixture)",
        published_date=published_date or FIXTURE_PUBLISHED_DATE,
        effective_time=FIXTURE_EFFECTIVE_TIME,
        retrieved_at=FIXTURE_RETRIEVED_AT,
        document_hash=FIXTURE_DOCUMENT_HASH,
        section_lists={
            "contraindications": [CONTRAINDICATIONS_TEXT],
        },
        raw_xml_bytes=FIXTURE_RAW_XML,
    )
