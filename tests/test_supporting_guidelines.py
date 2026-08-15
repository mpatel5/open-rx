"""Tests for supporting guideline resolution on clinical findings."""

from __future__ import annotations

import unittest

from backend.services.findings.supporting_guidelines import (
    geriatric_dose_reason_from_entry,
    resolve_supporting_guidelines,
)


class SupportingGuidelinesTests(unittest.TestCase):
    def test_resolves_beers_for_zolpidem_geriatric_dose_finding(self) -> None:
        entry = {
            "structured_criterion_id": "crit_dose_override_zolpidem_geriatric_max",
            "medication": "Zolpidem",
            "evidence": [{"source": "FDA label"}],
        }
        guidelines = resolve_supporting_guidelines(entry, patient={"age": 78})
        self.assertEqual(len(guidelines), 1)
        self.assertEqual(guidelines[0]["id"], "crit_deprescribing_beers_zolpidem_elderly")
        self.assertEqual(guidelines[0]["relationship"], "supporting")
        self.assertIn("AGS Beers Criteria", guidelines[0]["guidelineDisplay"])
        self.assertIn("FDA label", guidelines[0]["howItSupports"])
        self.assertIn("did not independently generate", guidelines[0]["recommendationNote"])
        self.assertIn("agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372", guidelines[0]["navigationUrl"] or "")
        self.assertIn("agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372", guidelines[0]["originalSourceUrl"] or "")
        self.assertNotIn("canonicalUrl", guidelines[0])

    def test_returns_empty_when_no_supporting_guidelines(self) -> None:
        entry = {
            "structured_criterion_id": "crit_unknown",
            "evidence": [{"source": "FDA label"}],
        }
        self.assertEqual(resolve_supporting_guidelines(entry), [])

    def test_geriatric_dose_reason_prefers_recommended_dose_wording(self) -> None:
        entry = {
            "dose_check": {
                "status": "exceeds_limit",
                "max_parsed_mg": 5,
            },
        }
        reason = geriatric_dose_reason_from_entry(entry)
        self.assertEqual(
            reason,
            "Documented regimen exceeds the FDA-recommended geriatric dose of 5 mg/day.",
        )


if __name__ == "__main__":
    unittest.main()
