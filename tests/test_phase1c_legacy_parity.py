"""Phase 1C — source fidelity vs legacy parity (separate concerns)."""

from __future__ import annotations

import os
import tempfile

import pytest

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_phase1c_legacy_parity.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.models.finding import Finding
from backend.services.dosing import build_dose_adjustment_report
from backend.services.findings.adapters import adapt_renal_dose_report
from backend.services.knowledge.dailymed_snapshot_pipeline import build_dailymed_source_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med
from tests.phase1c_dailymed_fixtures import (
    SNAPSHOT_ID,
    fixture_document_fetcher,
    fixture_search_result,
    fixture_subject_codes,
)


def _is_source_extracted_renal_contraindication(finding: Finding) -> bool:
    if finding.category != "renal_contraindication":
        return False
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return str(criterion_id).startswith("crit_src_")


def _is_legacy_metformin_renal_contraindication(finding: Finding) -> bool:
    med = str(finding.medication or finding.display_name or "").lower()
    if "metformin" not in med:
        return False
    recommendation = str(finding.recommendation or "").lower()
    if finding.severity == "high" and "contraindicated" in recommendation:
        return True
    return "below 30" in recommendation and "egfr" in recommendation


@pytest.fixture
def source_extracted_snapshot_active(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )
    build_dailymed_source_snapshot(
        ingredient_name="metformin",
        subject_codes=fixture_subject_codes(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1C legacy parity fixture snapshot",
        validation_record_id="val_phase1c_legacy_parity",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
        mark_active=True,
    )
    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    yield snapshot
    deactivate_knowledge_snapshot()


def test_source_fidelity_uses_dailymed_span_not_proof_slice_language(
    source_extracted_snapshot_active,
):
    snapshot = source_extracted_snapshot_active
    renal = [
        item for item in snapshot.criteria
        if item.get("criterionType") == "renal_contraindication"
    ]
    assert len(renal) == 1
    criterion = renal[0]
    assert criterion["id"] != "crit_metformin_egfr30"
    assert "Do not use in patients with an eGFR below 30" in criterion["sourceLanguage"]
    assert criterion["provenanceClassification"] == "source_extracted"
    provenance = criterion["sourceProvenance"]
    assert provenance["labelSetId"]
    assert provenance["documentHash"]
    assert provenance["sourceSpanOriginal"] in criterion["sourceLanguage"]


def test_legacy_parity_fires_on_low_egfr_without_using_proof_slice_id(
    source_extracted_snapshot_active,
):
    seed_label_fixtures()
    patient = {"age": 75, "sex": "male", "labs": {"egfr": 25}}
    meds = [_med("Metformin 500 mg daily", "metformin")]
    dose_report = build_dose_adjustment_report(meds, patient)
    legacy = adapt_renal_dose_report(dose_report)
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=meds,
        snapshot=source_extracted_snapshot_active,
    )

    legacy_matches = [item for item in legacy if _is_legacy_metformin_renal_contraindication(item)]
    governed_matches = [
        item for item in governed if _is_source_extracted_renal_contraindication(item)
    ]
    assert legacy_matches
    assert governed_matches
    assert governed_matches[0].finding_id != "crit_metformin_egfr30"
    assert governed_matches[0].severity in {"high", "moderate"}


def test_legacy_parity_quiet_when_egfr_above_threshold(source_extracted_snapshot_active):
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 45}}
    meds = [_med("Metformin 1000 mg tablet twice daily", "metformin")]
    dose_report = build_dose_adjustment_report(meds, patient)
    legacy = adapt_renal_dose_report(dose_report)
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=meds,
        snapshot=source_extracted_snapshot_active,
    )
    assert not [item for item in legacy if _is_legacy_metformin_renal_contraindication(item)]
    assert not [item for item in governed if _is_source_extracted_renal_contraindication(item)]
