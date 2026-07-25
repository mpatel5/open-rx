"""Structural and behavioral guards — pregnancy copy-strength relocation (Milestone B1)."""

from __future__ import annotations

import inspect
import subprocess
from pathlib import Path

from backend.services.clinical.pregnancy_copy_strength import (
    pick_strongest_copy_candidate,
    pregnancy_copy_strength,
    select_strongest_pregnancy_excerpt,
)


def test_legacy_safety_module_absent():
    safety_path = (
        Path(__file__).resolve().parents[1]
        / "backend"
        / "services"
        / "safety"
        / "pregnancy_copy_strength.py"
    )
    assert not safety_path.exists()


def test_legacy_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            r"safety\.pregnancy_copy_strength",
            "--glob",
            "*.py",
            str(repo_root / "backend"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in (result.stdout or "").splitlines() if line.strip()]
    assert matches == []


def test_evidence_modules_import_clinical_copy_strength():
    from backend.services.evidence import medlineplus, mothertobaby

    medlineplus_source = inspect.getsource(medlineplus.extract_medlineplus_pregnancy_text)
    mothertobaby_source = inspect.getsource(mothertobaby._select_mothertobaby_pregnancy_excerpt)
    assert "clinical.pregnancy_copy_strength" in medlineplus_source
    assert "clinical.pregnancy_copy_strength" in mothertobaby_source
    assert "safety.pregnancy_copy_strength" not in medlineplus_source
    assert "safety.pregnancy_copy_strength" not in mothertobaby_source


def test_pregnancy_copy_strength_ranks_contraindication_above_uncertainty():
    strong = pregnancy_copy_strength(
        "This drug is contraindicated during pregnancy and may cause fetal harm."
    )
    weak = pregnancy_copy_strength(
        "It's not known if this drug increases the chance of birth defects."
    )
    assert strong > weak
    assert strong >= 85
    assert weak <= 20


def test_select_strongest_pregnancy_excerpt_prefers_warning_sentence():
    text = (
        "General information about this medicine. "
        "Contraindicated during pregnancy due to fetal toxicity. "
        "Take with food."
    )
    excerpt = select_strongest_pregnancy_excerpt(text)
    assert "contraindicated" in excerpt.lower() or "fetal toxicity" in excerpt.lower()


def test_pick_strongest_copy_candidate_tie_breaks_mothertobaby_over_dailymed():
    tied_text = "Not recommended during pregnancy."
    candidates = [
        {"kind": "dailymed", "text": tied_text},
        {"kind": "mothertobaby", "text": tied_text},
        {"kind": "medlineplus", "text": tied_text},
    ]
    winner = pick_strongest_copy_candidate(candidates)
    assert winner is not None
    assert winner["kind"] == "mothertobaby"
