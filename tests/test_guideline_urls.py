"""Tests for guideline reference URL resolution."""

from __future__ import annotations

import unittest

from backend.services.evidence.guideline_urls import (
    AGS_BEERS_CRITERIA_URL,
    lookup_guideline_url,
    resolve_guideline_reference_url,
)


class GuidelineUrlTests(unittest.TestCase):
    def test_beers_label_resolves_to_geriatrics_care_online(self) -> None:
        resolved = lookup_guideline_url(label="AGS Beers Criteria")
        self.assertEqual(resolved, AGS_BEERS_CRITERIA_URL)

    def test_default_original_source_url_for_beers(self) -> None:
        from backend.services.evidence.guideline_urls import (
            AGS_BEERS_ORIGINAL_PUBLICATION_URL,
            default_original_source_url,
        )

        resolved = default_original_source_url(
            label="AGS Beers Criteria",
            organization="American Geriatrics Society",
            canonical_url=AGS_BEERS_CRITERIA_URL,
        )
        self.assertEqual(resolved, AGS_BEERS_ORIGINAL_PUBLICATION_URL)

    def test_stale_beers_article_url_is_not_rewritten_into_navigation(self) -> None:
        resolved = resolve_guideline_reference_url(
            "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10586187/",
            label="",
        )
        self.assertEqual(resolved, "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10586187/")
        navigation = lookup_guideline_url(label="AGS Beers Criteria")
        self.assertEqual(navigation, AGS_BEERS_CRITERIA_URL)

    def test_kdigo_label_resolves_to_guidelines_home(self) -> None:
        resolved = lookup_guideline_url(label="KDIGO CKD Guideline")
        self.assertEqual(resolved, "https://kdigo.org/guidelines/")

    def test_ada_label_resolves_to_standards_of_care(self) -> None:
        resolved = lookup_guideline_url(label="ADA Standards of Care")
        self.assertEqual(
            resolved,
            "https://diabetesjournals.org/care/issue/49/Supplement_1",
        )

    def test_non_guideline_url_is_left_unchanged(self) -> None:
        url = "https://example.test/guideline"
        self.assertEqual(resolve_guideline_reference_url(url, label="Example"), url)


if __name__ == "__main__":
    unittest.main()
