"""Pregnancy co-source attachment for review finding cards."""

from backend.api import extract_actions
from backend.services.clinical.pregnancy_co_sources import attach_pregnancy_co_sources


def _pregnancy_contraindication_entry():
    return {
        "medication": "methotrexate",
        "matched_condition": "pregnancy",
        "category": "pregnancy",
        "severity": "high",
        "match_type": "label_contraindication",
        "recommendation": "Methotrexate is contraindicated in pregnant women.",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=abc",
        "section": "contraindications",
        "evidence": [
            {
                "source": "FDA DailyMed",
                "type": "label_contraindication",
                "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=abc",
                "section": "contraindications",
            }
        ],
    }


def test_contraindication_pregnancy_finding_includes_mothertobaby(monkeypatch):
    monkeypatch.setattr(
        "backend.services.evidence.mothertobaby.fetch_mothertobaby_record",
        lambda *args, **kwargs: None,
    )
    finding = attach_pregnancy_co_sources(_pregnancy_contraindication_entry())
    sources = {item.get("source") for item in finding.get("evidence") or []}
    assert any("MotherToBaby" in str(source) for source in sources)
    assert finding.get("mothertobaby", {}).get("database_url") == (
        "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/"
    )


def test_extract_actions_merges_pregnancy_evidence_when_deduping(monkeypatch):
    monkeypatch.setattr(
        "backend.services.evidence.mothertobaby.fetch_mothertobaby_record",
        lambda *args, **kwargs: None,
    )
    catalog = {
        "ci_mtx": attach_pregnancy_co_sources(_pregnancy_contraindication_entry()),
        "repro_mtx": {
            "medication": "methotrexate",
            "category": "pregnancy",
            "severity": "high",
            "match_type": "medlineplus_pregnancy",
            "recommendation": "Methotrexate is not safe during pregnancy.",
            "evidence": [
                {
                    "source": "MedlinePlus",
                    "reference_url": "https://medlineplus.gov/druginfo/meds/a682019.html",
                    "section": "Patient drug information",
                    "role": "primary",
                },
            ],
        },
    }

    actions = extract_actions({"recommendations": []}, findings_catalog=catalog)
    mtx = next(a for a in actions if str(a.get("medication", "")).lower() == "methotrexate")
    urls = {str(item.get("reference_url") or item.get("url") or "") for item in mtx.get("evidence") or []}
    assert "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/" in urls
    assert any("medlineplus.gov" in url for url in urls)
    assert any("dailymed" in url.lower() for url in urls)
