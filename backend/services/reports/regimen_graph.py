"""Context-aware interaction recommendations and patient-level regimen network graphs."""

from __future__ import annotations

import re


def _normalize_token(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip().split()[0] if name else ""


def _pair_tokens(drug_a: str, drug_b: str) -> frozenset[str]:
    return frozenset({_normalize_token(drug_a), _normalize_token(drug_b)})


def _infer_interaction_likelihood(
    *,
    severity_group: str | None,
    outcome: str | None,
    patient: dict | None = None,
    finding_type: str = "interaction",
) -> str:
    outcome_l = (outcome or "").lower()
    potassium = _potassium(patient)
    if "bleeding" in outcome_l:
        return "Likely"
    if finding_type == "duplicate_therapy":
        return "Likely"
    if "hyperkalemia" in outcome_l and potassium is not None and potassium >= 5.0:
        return "Likely"
    if severity_group == "Critical":
        return "Likely"
    if severity_group == "Moderate":
        return "Possible"
    return "Uncommon"


def _egfr(patient: dict | None) -> float | None:
    labs = (patient or {}).get("labs") or {}
    value = labs.get("egfr")
    return float(value) if value is not None else None


def _potassium(patient: dict | None) -> float | None:
    labs = (patient or {}).get("labs") or {}
    value = labs.get("potassium")
    return float(value) if value is not None else None


def _has_sglt2_recommendation(guideline_report: dict | None) -> bool:
    for item in (guideline_report or {}).get("findings") or []:
        text = " ".join(
            str(part).lower()
            for part in (
                item.get("recommendation"),
                item.get("reason"),
                item.get("summary"),
            )
        )
        if "sglt2" in text:
            return True
    return False


def build_contextual_interaction_recommendation(
    drug_a: str,
    drug_b: str,
    *,
    patient: dict | None = None,
    guideline_report: dict | None = None,
    active_generics: set[str] | None = None,
    default: str = "",
) -> str:
    """Incorporate patient context into pair-level recommendations."""
    tokens = _pair_tokens(drug_a, drug_b)
    active = {token.lower() for token in (active_generics or set())}
    egfr = _egfr(patient)
    potassium = _potassium(patient)

    if tokens == {"metformin", "glipizide"}:
        steps: list[str] = []
        if egfr is not None and egfr < 45:
            if egfr < 30:
                steps.append("Avoid metformin when eGFR is below 30 unless benefits clearly outweigh risks")
            else:
                steps.append(f"Reduce metformin to 500 mg twice daily (eGFR {egfr:g})")
        elif egfr is not None:
            steps.append("Review metformin dose for renal function")
        if _has_sglt2_recommendation(guideline_report) or "ckd" in " ".join(
            str(item).lower() for item in (patient or {}).get("conditions") or []
        ):
            steps.append("Replace glipizide with SGLT2 inhibitor (e.g., empagliflozin) for cardiorenal benefit")
        else:
            steps.append("Review glipizide in older adults with CKD — hypoglycemia risk")
        steps.append("Monitor HbA1c in 3 months after regimen change")
        return ". ".join(steps) + "."

    if tokens == {"lisinopril", "spironolactone"} or tokens == {"spironolactone", "lisinopril"}:
        if potassium is not None and potassium >= 5.0:
            return (
                f"Serum potassium is {potassium:g}. Consider holding or reducing spironolactone until "
                "hyperkalemia is addressed; monitor potassium and renal function within 3–7 days."
            )
        return (
            "Dual RAAS blockade increases hyperkalemia risk. Monitor potassium and creatinine; "
            "avoid combination when K+ is elevated."
        )

    if tokens & {"ibuprofen", "warfarin"} == tokens or tokens & {"aspirin", "warfarin"} == tokens:
        if "ibuprofen" in tokens:
            return (
                "Avoid ibuprofen when possible; prefer acetaminophen for analgesia. "
                "Monitor INR and bleeding symptoms if NSAID use is unavoidable."
            )
        return (
            "Avoid routine aspirin–warfarin combination unless guideline-directed. "
            "Monitor for bleeding and educate on warning signs."
        )

    if tokens == {"lisinopril", "ibuprofen"}:
        return (
            "NSAIDs reduce renal perfusion and may worsen CKD and hyperkalemia on ACE inhibitor therapy. "
            "Avoid ibuprofen; prefer acetaminophen."
        )

    if tokens == {"ibuprofen", "spironolactone"}:
        return (
            "NSAIDs may reduce renal function and worsen hyperkalemia with spironolactone. "
            "Avoid ibuprofen when possible."
        )

    if "statin" in " ".join(tokens) and len(tokens & {"atorvastatin", "simvastatin", "rosuvastatin", "pravastatin", "lovastatin", "fluvastatin"}) >= 2:
        return "STOP duplicate statin therapy; continue a single statin at guideline-appropriate intensity."

    if tokens == {"allopurinol", "warfarin"}:
        if egfr is not None and egfr < 60:
            return (
                f"Reduce allopurinol to 100–200 mg daily in CKD (eGFR {egfr:g}); "
                "monitor INR and renal function."
            )
        return "Monitor INR when starting or changing allopurinol with warfarin."

    return default


def build_regimen_network_graph(
    interactions: list[dict],
    *,
    patient: dict | None = None,
    recommended_regimen: dict | None = None,
) -> str:
    """Patient-level network view aggregating related interactions and dose pathways."""
    lines: list[str] = []
    egfr = _egfr(patient)

    bleeding_meds: set[str] = set()
    for item in interactions:
        outcome = (item.get("outcome") or "").lower()
        if "bleeding" in outcome:
            bleeding_meds.add(item.get("drug_a_display") or item.get("drug_a") or "")
            bleeding_meds.add(item.get("drug_b_display") or item.get("drug_b") or "")

    if {"warfarin", "aspirin"} & {m.lower() for m in bleeding_meds if m}:
        lines.extend([
            "Bleeding risk network",
            "                 Aspirin",
            "                    |",
            "                    |",
            "Warfarin ---------- Major GI bleeding",
        ])
        extras = sorted(
            name for name in bleeding_meds
            if name and _normalize_token(name) not in {"warfarin", "aspirin"}
        )
        for name in extras[:3]:
            lines.extend([
                "      \\",
                "       \\",
                f"    {name}",
            ])
        lines.append("")

    raas_pairs = [
        item for item in interactions
        if {"lisinopril", "spironolactone"} <= {
            item.get("drug_a", ""),
            item.get("drug_b", ""),
        }
    ]
    if raas_pairs:
        outcome = raas_pairs[0].get("outcome") or "Hyperkalemia"
        lines.extend([
            "Hyperkalemia / RAAS network",
            "Lisinopril",
            "      \\",
            "       \\",
            "    Spironolactone",
            "         \\",
            "          \\",
            f"       {outcome}",
            "",
        ])

    if egfr is not None and egfr < 45:
        target = "500 mg BID" if egfr >= 30 else "Avoid / hold"
        lines.extend([
            "CKD dose-adjustment pathway",
            "CKD",
            " ↓",
            "Metformin",
            " ↓",
            "Lactic acidosis risk",
            " ↓",
            f"Dose reduction → {target}",
            "",
        ])

    statin_dup = next(
        (
            item for item in interactions
            if item.get("finding_type") == "duplicate_therapy"
            and "statin" in (item.get("outcome") or "").lower()
        ),
        None,
    )
    if statin_dup:
        lines.extend([
            "Statin optimization pathway",
            "Atorvastatin",
            "      \\",
            "       \\",
            "    Simvastatin (STOP)",
            "         \\",
            "          \\",
            "       Duplicate statin / myopathy risk",
            "",
        ])

    diabetes_change = next(
        (
            row for row in (recommended_regimen or {}).get("regimen_plan") or []
            if _normalize_token(row.get("medication")) == "glipizide"
            and (row.get("action") or "").lower() in {"replace", "switch", "stop"}
        ),
        None,
    )
    if diabetes_change:
        lines.extend([
            "Diabetes regimen optimization",
            "Glipizide",
            " ↓",
            "Hypoglycemia risk (CKD + age)",
            " ↓",
            "Replace with empagliflozin",
            " ↓",
            "Monitor HbA1c at 3 months",
            "",
        ])

    return "\n".join(lines).rstrip()
