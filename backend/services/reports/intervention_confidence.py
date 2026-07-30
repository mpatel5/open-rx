"""Link outcome confidence to the interventions that drive them."""

from __future__ import annotations

import re

from backend.services.reports.evidence_provenance import (
    build_confidence_patient_context,
    compute_recommendation_confidence,
)
from backend.services.reports.shared_decision_making import (
    _RECOMMENDATION_PROFILES,
    _profile_for_change,
)


def _normalize_token(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip().split()[0] if name else ""


def _max_confidence(*candidates: dict | None) -> dict | None:
    valid = [item for item in candidates if item and item.get("percent") is not None]
    if not valid:
        return None
    return max(valid, key=lambda item: item["percent"])


def _catalog_pair_confidence(
    catalog: dict | None,
    drug_a: str,
    drug_b: str,
) -> dict | None:
    target = tuple(sorted({_normalize_token(drug_a), _normalize_token(drug_b)} - {""}))
    if len(target) != 2:
        return None
    for item in (catalog or {}).get("interactions") or []:
        pair = tuple(sorted({item.get("drug_a") or "", item.get("drug_b") or ""}))
        if pair == target:
            return item.get("recommendation_confidence")
    return None


def _catalog_confidence_for_med(catalog: dict | None, med_token: str) -> tuple[dict | None, str | None]:
    token = _normalize_token(med_token)
    if not token:
        return None, None
    best: dict | None = None
    best_label: str | None = None
    for item in (catalog or {}).get("interactions") or []:
        if token not in {item.get("drug_a"), item.get("drug_b")}:
            continue
        confidence = item.get("recommendation_confidence")
        if not confidence or confidence.get("percent") is None:
            continue
        if best is None or confidence["percent"] > best["percent"]:
            best = confidence
            best_label = item.get("pair_label") or item.get("recommendation")
    return best, best_label


def _profile_confidence(profile_key: str, *, patient: dict | None = None) -> dict | None:
    profile = _RECOMMENDATION_PROFILES.get(profile_key)
    if not profile:
        return None
    evidence = list(profile.get("evidence_basis") or [])
    if not evidence:
        return None
    patient_ctx = build_confidence_patient_context(
        patient,
        finding_type="guideline",
        recommendation=profile.get("title"),
    )
    return compute_recommendation_confidence(evidence, patient_context=patient_ctx)


def _change_confidence(
    change: dict,
    *,
    catalog: dict | None = None,
    patient: dict | None = None,
) -> tuple[dict | None, str | None]:
    med = _normalize_token(change.get("medication"))
    profile = _profile_for_change(change)
    if profile:
        evidence = list(profile.get("evidence_basis") or [])
        patient_ctx = build_confidence_patient_context(
            patient,
            finding_type="guideline",
            recommendation=profile.get("title"),
        )
        confidence = compute_recommendation_confidence(evidence, patient_context=patient_ctx)
        title = profile.get("title") or change.get("medication")
        return confidence, title

    if med:
        pair_conf = _catalog_pair_confidence(catalog, med, "warfarin")
        if pair_conf:
            return pair_conf, f"{change.get('medication')} + Warfarin"
        catalog_conf, label = _catalog_confidence_for_med(catalog, med)
        if catalog_conf:
            return catalog_conf, label
    return None, None


def _regimen_row_confidence(
    row: dict,
    *,
    catalog: dict | None = None,
    patient: dict | None = None,
) -> tuple[dict | None, str | None]:
    med = _normalize_token(row.get("medication"))
    action = (row.get("action") or "").lower()
    if med in _RECOMMENDATION_PROFILES and action in {"stop", "replace", "deprescribe", "switch"}:
        confidence = _profile_confidence(med, patient=patient)
        if confidence:
            action_label = (row.get("action") or "Change").strip()
            return confidence, f"{action_label} {row.get('medication')}"

    if med:
        pair_conf = _catalog_pair_confidence(catalog, med, "warfarin")
        if pair_conf:
            return pair_conf, f"{row.get('medication')} + Warfarin"
        catalog_conf, label = _catalog_confidence_for_med(catalog, med)
        if catalog_conf:
            return catalog_conf, label

    if med == "empagliflozin" and action == "add":
        confidence = _profile_confidence("glipizide", patient=patient)
        if confidence:
            return confidence, f"Add {row.get('medication')}"

    return None, None


def resolve_outcome_intervention_confidence(
    outcome_key: str,
    *,
    interaction_catalog: dict | None = None,
    recommended_regimen: dict | None = None,
    patient: dict | None = None,
    active: bool = True,
) -> tuple[dict | None, str | None]:
    """Return intervention-linked confidence for a projected clinical outcome."""
    if not active:
        return None, None

    regimen = recommended_regimen or {}
    plan = regimen.get("regimen_plan") or []
    changes = regimen.get("changes") or []
    candidates: list[tuple[dict, str]] = []

    if outcome_key == "bleeding_risk":
        for row in plan:
            med = _normalize_token(row.get("medication"))
            action = (row.get("action") or "").lower()
            if action in {"stop", "replace", "deprescribe"} and med in {"ibuprofen", "aspirin", "naproxen"}:
                conf, source = _regimen_row_confidence(row, catalog=interaction_catalog, patient=patient)
                if conf and source:
                    candidates.append((conf, source))
        for change in changes:
            med = _normalize_token(change.get("medication"))
            if med in {"ibuprofen", "aspirin"}:
                conf, source = _change_confidence(change, catalog=interaction_catalog, patient=patient)
                if conf and source:
                    candidates.append((conf, source))
        for item in (interaction_catalog or {}).get("interactions") or []:
            outcome = (item.get("outcome") or "").lower()
            effect = (item.get("clinical_effect") or "").lower()
            rec = (item.get("recommendation") or "").lower()
            if "bleed" in outcome or "bleed" in effect or "bleed" in rec:
                confidence = item.get("recommendation_confidence")
                if confidence:
                    label = item.get("pair_label") or item.get("recommendation") or "Bleeding interaction"
                    candidates.append((confidence, label))

    elif outcome_key == "hypoglycemia_risk":
        for row in plan:
            if _normalize_token(row.get("medication")) == "glipizide" and (
                (row.get("action") or "").lower() in {"replace", "stop", "switch"}
            ):
                conf, source = _regimen_row_confidence(row, catalog=interaction_catalog, patient=patient)
                if conf and source:
                    candidates.append((conf, source))
        for change in changes:
            if _normalize_token(change.get("medication")) == "glipizide":
                conf, source = _change_confidence(change, catalog=interaction_catalog, patient=patient)
                if conf and source:
                    candidates.append((conf, source))

    elif outcome_key in {"cardiovascular_protection", "kidney_protection"}:
        for row in plan:
            med = _normalize_token(row.get("medication"))
            if med in {"empagliflozin", "dapagliflozin", "canagliflozin"} and (
                (row.get("action") or "").lower() == "add"
            ):
                conf, source = _regimen_row_confidence(row, catalog=interaction_catalog, patient=patient)
                if conf and source:
                    candidates.append((conf, source))
        for change in changes:
            replacement = _normalize_token(change.get("replacement"))
            if replacement in {"empagliflozin", "dapagliflozin", "canagliflozin"}:
                conf, source = _change_confidence(change, catalog=interaction_catalog, patient=patient)
                if conf and source:
                    candidates.append((conf, source))

    elif outcome_key == "hospitalization_risk":
        for key in ("bleeding_risk", "hypoglycemia_risk"):
            conf, source = resolve_outcome_intervention_confidence(
                key,
                interaction_catalog=interaction_catalog,
                recommended_regimen=recommended_regimen,
                patient=patient,
                active=True,
            )
            if conf and source:
                candidates.append((conf, source))

    if not candidates:
        return None, None

    best_conf, best_source = max(candidates, key=lambda item: item[0]["percent"])
    return best_conf, best_source
