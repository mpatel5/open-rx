"""Patient doctor questions should come from review findings, not hardcoded pairs."""

from backend.services.reports.patient_report import (
    _personalized_doctor_questions,
    build_patient_report,
)


def test_low_egfr_alone_does_not_ask_about_diabetes_medicine():
    questions = _personalized_doctor_questions(
        patient={"age": 70, "labs": {"egfr": 28}},
        executive_summary={"top_priorities": []},
        medication_optimization_plan={"action_plan": [], "interaction_catalog": {"interactions": []}},
        recommended_regimen={"changes": []},
    )
    assert questions
    assert all("diabetes medicine" not in q.lower() for q in questions)


def test_questions_name_medicines_from_findings():
    questions = _personalized_doctor_questions(
        patient={"age": 32, "sex": "female", "pregnant": True, "labs": {}},
        executive_summary={
            "top_priorities": [
                {
                    "medication": "methotrexate",
                    "action": "Review methotrexate in pregnancy",
                    "reason": "Contraindicated in pregnancy",
                }
            ]
        },
        medication_optimization_plan={"action_plan": [], "interaction_catalog": {"interactions": []}},
        recommended_regimen={"changes": []},
    )
    assert any("methotrexate" in q.lower() and "pregnancy" in q.lower() for q in questions)
    assert all("diabetes medicine" not in q.lower() for q in questions)
    assert all("blood thinner" not in q.lower() for q in questions)


def test_interaction_finding_asks_about_those_medicines_not_templates():
    questions = _personalized_doctor_questions(
        patient={"age": 60, "labs": {}},
        executive_summary={"top_priorities": []},
        medication_optimization_plan={
            "action_plan": [],
            "interaction_catalog": {
                "interactions": [
                    {
                        "pair_label": "Ibuprofen + Warfarin",
                        "outcome": "Increased bleeding risk",
                        "finding_type": "interaction",
                    }
                ]
            },
        },
        recommended_regimen={"changes": []},
    )
    assert any("ibuprofen" in q.lower() for q in questions)
    # Old hardcoded template should not be forced in.
    assert "Is ibuprofen safe with my blood thinner?" not in questions


def test_cost_question_included_when_prices_exist():
    questions = _personalized_doctor_questions(
        patient={"age": 40, "labs": {}},
        executive_summary={"top_priorities": []},
        medication_optimization_plan={"action_plan": [], "interaction_catalog": {"interactions": []}},
        recommended_regimen={"changes": []},
        cost_optimization_report={
            "estimated_monthly_regimen_cost": 22.0,
            "medication_prices": [
                {"medication": "atorvastatin", "estimated_monthly_cost": 11.5},
                {"medication": "lisinopril", "estimated_monthly_cost": 10.5},
            ],
        },
    )
    assert any("cost" in q.lower() for q in questions)
    assert any("atorvastatin" in q.lower() for q in questions)


def test_build_patient_report_passes_registry_into_questions():
    report = build_patient_report(
        patient={"age": 40, "labs": {"egfr": 30}},
        executive_summary={"top_priorities": []},
        medication_optimization_plan={"action_plan": []},
        recommended_regimen={"changes": []},
        recommendation_registry={
            "recommendations": [
                {
                    "medication": "lisinopril",
                    "title": "Monitor potassium",
                    "reason": "ACE inhibitor with reduced kidney function",
                    "action": {"display": "Review lisinopril kidney dosing"},
                }
            ]
        },
    )
    questions = report["questions_for_your_doctor"]
    assert any("lisinopril" in q.lower() for q in questions)
    assert all("diabetes medicine" not in q.lower() for q in questions)
