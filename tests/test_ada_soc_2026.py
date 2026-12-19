"""ADA 2026 Tier 6 recommendation parsing and retrieval tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.paths import PROJECT_ROOT
from backend.services.evidence.acquisition.ada_soc_parser import (
    ADA_PARTITION,
    RECOMMENDATIONS_JSONL,
    classify_package,
    extraction_quality_notes,
    list_ada_packages,
    load_recommendations,
    parse_package,
    parse_section_extracted,
)
from backend.services.evidence.acquisition.ada_soc_retrieve import (
    evaluate_test_cases,
    retrieve_ada_recommendations,
)

PRIORITY_SECTIONS = {
    "9": ADA_PARTITION / "soc_2026_dc26s009_2026",
    "10": ADA_PARTITION / "soc_2026_dc26s010_2026",
    "11": ADA_PARTITION / "soc_2026_dc26s011_2026",
    "15": ADA_PARTITION / "soc_2026_dc26s015_2026",
}


@pytest.fixture(scope="module")
def ada_records() -> list[dict]:
    if not RECOMMENDATIONS_JSONL.is_file():
        pytest.skip("ADA recommendation store not built")
    rows = load_recommendations()
    if len(rows) < 100:
        pytest.skip("ADA recommendation store looks incomplete")
    return rows


def test_twenty_one_ada_packages_classified():
    packages = list_ada_packages()
    assert len(packages) == 21
    roles = []
    for pkg in packages:
        meta = json.loads((pkg / "meta.json").read_text(encoding="utf-8"))
        roles.append(meta.get("document_role"))
        assert meta.get("sha256")
        assert meta.get("downloaded_at") == "2026-07-18"
        assert meta.get("effective_year") == 2026
        assert meta.get("status") == "active"
        assert meta.get("supersedes_version") == "2025"
        assert meta.get("official_source") is True
        assert meta.get("permission_status") == "internal_research_only"
        assert "retrieval_enabled" in meta
        assert "retrieval_priority" in meta
    assert roles.count("clinical_guideline") == 17
    assert roles.count("administrative") == 3
    assert roles.count("revision_summary") == 1


def test_classify_roles_for_admin_packages():
    intro = ADA_PARTITION / "soc_2026_dc26sint_2026"
    rev = ADA_PARTITION / "soc_2026_dc26srev_2026"
    dis = ADA_PARTITION / "soc_2026_dc26sdis_2026"
    suppl = ADA_PARTITION / "soc_2026_dca_soc_2026_suppl_2026"
    assert classify_package(intro)["retrieval_enabled"] is False
    assert classify_package(dis)["retrieval_enabled"] is False
    assert classify_package(suppl)["retrieval_enabled"] is False
    rev_meta = classify_package(rev)
    assert rev_meta["document_role"] == "revision_summary"
    assert rev_meta["retrieval_enabled"] is True
    assert rev_meta["retrieval_priority"] == 10
    assert rev_meta["supports_patient_recommendations"] is False


@pytest.mark.requires_evidence_corpus("diabetes/ada/soc_2026_dc26s009_2026", "diabetes/ada/soc_2026_dc26s010_2026", "diabetes/ada/soc_2026_dc26s011_2026", "diabetes/ada/soc_2026_dc26s015_2026")
@pytest.mark.parametrize("section,package", sorted(PRIORITY_SECTIONS.items()))
def test_priority_sections_parse_recommendations(section: str, package: Path):
    recs = parse_package(package)
    assert len(recs) >= 15
    graded = [r for r in recs if r.evidence_grade]
    assert len(graded) / len(recs) >= 0.8
    for rec in recs:
        assert "mL/min/ 1.73" not in rec.recommendation_text
        assert not rec.recommendation_text.endswith("mL/min/")


@pytest.mark.requires_evidence_corpus("diabetes/ada/soc_2026_dc26s011_2026")
def test_section_11_sglt2_and_grades():
    pkg = PRIORITY_SECTIONS["11"]
    recs = {r.recommendation_number: r for r in parse_package(pkg)}
    assert "11.7a" in recs
    assert recs["11.7a"].evidence_grade == "A"
    text = recs["11.7a"].recommendation_text.lower()
    assert "sglt" in text or "sodium" in text
    assert recs["11.7a"].journal_page


@pytest.mark.requires_evidence_corpus("diabetes/ada/soc_2026_dc26s009_2026")
def test_section_9_metformin_narrative_attached():
    pkg = PRIORITY_SECTIONS["9"]
    recs = {r.recommendation_number: r for r in parse_package(pkg)}
    assert "9.10" in recs
    assert recs["9.10"].evidence_grade == "A"
    blob = (recs["9.10"].recommendation_text + " " + recs["9.10"].rationale).lower()
    assert "metformin" in blob
    assert "<30" in blob or "contraindicat" in blob


@pytest.mark.requires_evidence_corpus("diabetes/ada/soc_2026_dc26s011_2026")
def test_extraction_quality_notes_flag_soft_hyphens():
    text = PRIORITY_SECTIONS["11"].joinpath("extracted.txt").read_text(encoding="utf-8")
    notes = extraction_quality_notes("11", text)
    assert notes["journal_page_markers"] >= 10
    assert notes["soft_hyphen_count"] > 0


def test_does_not_treat_scientific_decimals_as_recommendations():
    sample = (
        "Recommendations\n"
        "9.10 In adults with type 2 diabetes who have CKD "
        "(eGFR 20–60 mL/min/\n"
        "1.73 m2 and/or albuminuria), an SGLT2 inhibitor is recommended. A\n"
        "Prose continues here about outcomes.\n"
    )
    recs = parse_section_extracted(
        sample,
        section_number="9",
        source_package="fixture",
    )
    assert len(recs) == 1
    assert recs[0].recommendation_number == "9.10"
    assert "1.73" in recs[0].recommendation_text
    assert recs[0].evidence_grade == "A"


def test_retrieval_five_scenarios(ada_records):
    report = evaluate_test_cases(ada_records)
    assert report["total"] == 5
    assert report["passed"] == 5, json.dumps(report["results"], indent=2)
    assert report["pass_rate"] == 100.0


def test_metformin_egfr_milestone(ada_records):
    hits = retrieve_ada_recommendations(
        "Metformin with eGFR 24",
        records=ada_records,
        top_k=3,
    )
    assert hits
    top = hits[0]
    assert top["section_number"] in {"9", "11"}
    assert top.get("recommendation_number")
    assert top.get("evidence_grade")
    assert top.get("journal_page") or top.get("page") is not None
    assert top.get("source_package")
    hay = (top.get("recommendation_text") or "") + " " + (top.get("rationale") or "")
    assert "metformin" in hay.lower()
    assert "<30" in hay or "contraindicat" in hay.lower()


def test_recommendation_store_path_exists():
    assert RECOMMENDATIONS_JSONL.is_file()
    assert str(RECOMMENDATIONS_JSONL).startswith(str(PROJECT_ROOT))
