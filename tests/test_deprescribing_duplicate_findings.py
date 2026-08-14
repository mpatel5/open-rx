from backend.services.clinical.deprescribing_context import (
    findings_from_duplicate_therapy_report,
)


def test_empty_duplicate_rows_do_not_crash():
    findings = findings_from_duplicate_therapy_report(
        {
            "duplicates": [
                {"severity": "moderate", "medications": []},
                {"matched_medications": ["", "  "]},
                {
                    "medications": ["Methadone", "Endocet"],
                    "recommendation": "Review opioid duplicate therapy",
                },
            ]
        }
    )
    assert len(findings) == 1
    assert findings[0].medications == ["Methadone", "Endocet"]
    assert findings[0].finding_id.startswith("duplicate_Methadone_")


def test_duplicate_report_none_safe():
    assert findings_from_duplicate_therapy_report(None) == []
    assert findings_from_duplicate_therapy_report({}) == []
