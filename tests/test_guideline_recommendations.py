"""Tests for structured guideline recommendations."""

from backend.services.evidence.guideline_recommendations import build_guideline_recommendations


def _af_route():
    return {
        "route_id": "atrial_fibrillation",
        "matched_condition": "Atrial fibrillation (persistent)",
        "display_name": "Atrial fibrillation",
        "society": "ACC/AHA",
        "guideline_title": "2023 ACC/AHA/ACCP/HRS Guideline for AF",
        "status": "retrieved",
        "evidence": [{
            "source_url": "https://www.heart.org/en/health-topics/atrial-fibrillation/treatment",
            "document_title": "AHA Atrial Fibrillation Treatment Overview",
            "text": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
            "similarity": 0.81,
            "recommendation_hint": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
            "excerpt_display": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
        }],
    }


def test_build_af_recommendations_from_retrieved_evidence():
    report = build_guideline_recommendations(
        guideline_routes=[_af_route()],
        guideline_evidence=_af_route()["evidence"],
        risk_calculators={
            "cha2ds2_vasc": {"score": 5},
            "has_bled": {"score": 2},
        },
        patient={"age": 76, "sex": "female"},
    )

    assert report["recommendation_count"] >= 1
    anticoag = next(
        item for item in report["recommendations"]
        if item["topic_id"] == "retrieved"
    )
    assert anticoag["guideline"]["society"] == "ACC/AHA"
    assert anticoag["condition"] == "Atrial fibrillation (persistent)"
    assert "oral anticoagulation" in anticoag["recommendation"].lower()
    assert anticoag["status"] == "retrieved"
    assert anticoag["evidence"]["source_url"].startswith("https://")


def test_build_recommendations_marks_pending_index_without_evidence():
    route = {
        "route_id": "asthma",
        "matched_condition": "Asthma",
        "display_name": "Asthma",
        "society": "GINA",
        "guideline_title": "GINA Asthma Strategy",
        "status": "source_not_indexed",
        "evidence": [],
    }
    report = build_guideline_recommendations(
        guideline_routes=[route],
        guideline_evidence=[],
        risk_calculators={},
        patient={"age": 40},
    )
    assert report["recommendation_count"] >= 1
    assert any(item["status"] in {"pending_index", "clinical_context_only"} for item in report["recommendations"])


def test_public_guideline_report_includes_recommendations():
    from backend.services.reports.public_view import public_guideline_report

    raw = {
        "guideline_finding_count": 0,
        "overall_severity": "none",
        "findings": [],
        "conditions_evaluated": 1,
        "risk_calculators": {},
        "guideline_recommendations": build_guideline_recommendations(
            guideline_routes=[_af_route()],
            guideline_evidence=_af_route()["evidence"],
            risk_calculators={"cha2ds2_vasc": {"score": 5}},
            patient={"age": 76, "sex": "female"},
        ),
    }
    public = public_guideline_report(raw)
    recs = public["guideline_recommendations"]["recommendations"]
    assert recs
    assert recs[0]["guideline"]["title"].startswith("2023 ACC/AHA")
