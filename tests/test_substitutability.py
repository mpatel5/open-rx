"""Substitutability tier and exclusion rules."""

from __future__ import annotations

from backend.services.optimization.substitutability import (
    RELEASE_EXTENDED,
    RELEASE_IMMEDIATE,
    allows_automatic_therapeutic_alternative,
    extract_release_profile,
    release_profiles_equivalent,
    substitution_exclusion_for_medication,
)


def test_release_profile_detects_er_vs_ir():
    assert extract_release_profile("metoprolol succinate ER 50 mg") == RELEASE_EXTENDED
    assert extract_release_profile("metoprolol tartrate 50 mg") == RELEASE_IMMEDIATE
    assert not release_profiles_equivalent(
        extract_release_profile("metoprolol ER"),
        extract_release_profile("metoprolol"),
    )


def test_warfarin_blocks_automatic_therapeutic_substitution():
    exclusion = substitution_exclusion_for_medication({
        "raw_name": "warfarin 5 mg",
        "generic_name": "warfarin",
        "related": {"IN": ["warfarin"]},
    })
    assert exclusion is not None
    assert exclusion["category"] == "narrow_therapeutic_index"
    assert allows_automatic_therapeutic_alternative({
        "raw_name": "warfarin 5 mg",
        "generic_name": "warfarin",
    }) is False


def test_lisinopril_allows_automatic_therapeutic_substitution():
    assert allows_automatic_therapeutic_alternative({
        "raw_name": "lisinopril 10 mg",
        "generic_name": "lisinopril",
        "related": {"IN": ["lisinopril"]},
    }) is True


def test_diskus_inhaler_is_excluded():
    exclusion = substitution_exclusion_for_medication({
        "raw_name": "Advair Diskus 250-50mcg",
        "generic_name": "fluticasone / salmeterol",
        "prescribed_form": "Diskus",
    })
    assert exclusion is not None
    assert exclusion["category"] == "complex_inhaler_device"
