"""Patient-specific interaction wording and template sanitization."""

from __future__ import annotations

import re

from backend.services.reports.clinical_recommendation import clinical_recommendation_text

_BOILERPLATE_PATTERNS = (
    re.compile(r"combined effects on hemostasis with", re.I),
    re.compile(r"partners may have additive or opposing pharmacologic effects", re.I),
    re.compile(r"may interact with .+ through additive or opposing", re.I),
    re.compile(r"may interact with .+ through altered absorption, metabolism, or elimination", re.I),
    re.compile(r"concurrent use with .+ may alter efficacy or toxicity of .+ therapy", re.I),
    re.compile(r"concurrent use with .+ may alter efficacy or toxicity", re.I),
    re.compile(r"review the need for concurrent therapy and monitor for interaction-related adverse effects\.?$", re.I),
)


def is_boilerplate_text(text: str | None) -> bool:
    """True when interaction copy is generic template noise rather than clinical detail."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return True
    return any(pattern.search(cleaned) for pattern in _BOILERPLATE_PATTERNS)

_BLEEDING_PARTNERS = frozenset({
    "aspirin", "ibuprofen", "naproxen", "warfarin", "clopidogrel", "apixaban",
})
_STATIN_NAMES = frozenset({
    "atorvastatin", "simvastatin", "rosuvastatin", "pravastatin", "lovastatin",
})
_ANTICOAGULANTS = frozenset({"warfarin", "apixaban", "rivaroxaban", "dabigatran"})
_CCB_TOKENS = frozenset({"amlodipine", "nifedipine", "felodipine", "diltiazem", "verapamil"})
_PPI_TOKENS = frozenset({
    "omeprazole", "esomeprazole", "pantoprazole", "lansoprazole", "rabeprazole", "dexlansoprazole",
})
_CYP_SENSITIVE_STATINS = frozenset({"simvastatin", "lovastatin"})


def _normalize(value: str | None) -> str:
    return (value or "").strip().lower()


def _ingredient_token(text: str) -> str:
    return _normalize(text).split()[0] if text else ""


def _partner_from_pair(pair_label: str, med_display: str) -> str:
    if "+" not in pair_label:
        return pair_label
    left, right = [part.strip() for part in pair_label.split("+", 1)]
    med = _normalize(med_display)
    if _normalize(left) in med or med in _normalize(left):
        return right
    if _normalize(right) in med or med in _normalize(right):
        return left
    return right


def _med_in_pair(med_display: str, pair: str) -> bool:
    if "+" not in pair:
        return False
    left, right = [part.strip() for part in pair.split("+", 1)]
    med_key = _ingredient_token(med_display)
    return med_key in _ingredient_token(left) or med_key in _ingredient_token(right)


def sanitize_interaction_text(text: str, *, pair_label: str = "", med_display: str = "") -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return cleaned

    lower = cleaned.lower()
    if "combined with ppis" in lower or "combined with ppi partners" in lower:
        partner = _partner_from_pair(pair_label, med_display)
        return (
            f"{partner} may alter gastric pH or CYP-mediated metabolism, changing exposure "
            "of co-prescribed medications."
        )
    if re.search(r"ppis combined with ppis", lower):
        partner = _partner_from_pair(pair_label, med_display)
        return f"Concurrent use with {partner} may alter drug absorption or metabolism."

    cleaned = re.sub(
        r"combined with [^.,;]+ partners may have additive or opposing pharmacologic effects\.?",
        "",
        cleaned,
        flags=re.I,
    ).strip(" —;.")
    return cleaned


def _is_bleeding_interaction(med_token: str, partner_token: str, reason: str) -> bool:
    tokens = {med_token, partner_token}
    reason_l = reason.lower()
    if tokens & _ANTICOAGULANTS and tokens & _CCB_TOKENS:
        return False

    high_risk_pairs = {
        frozenset({"warfarin", "aspirin"}),
        frozenset({"warfarin", "ibuprofen"}),
        frozenset({"warfarin", "naproxen"}),
        frozenset({"warfarin", "clopidogrel"}),
        frozenset({"aspirin", "ibuprofen"}),
        frozenset({"apixaban", "aspirin"}),
        frozenset({"apixaban", "ibuprofen"}),
    }
    if frozenset(tokens) in high_risk_pairs:
        return True
    return "bleeding" in reason_l or "hemorrhage" in reason_l


def _is_inr_interaction(med_token: str, partner_token: str, reason: str) -> bool:
    if med_token in _ANTICOAGULANTS or partner_token in _ANTICOAGULANTS:
        if partner_token in _STATIN_NAMES or med_token in _STATIN_NAMES:
            return "inr" in reason.lower() or "anticoagulant" in reason.lower() or "bleeding" in reason.lower()
        if "inr" in reason.lower() or "anticoagulant" in reason.lower():
            return True
    return False


def interaction_severity_group(finding: dict, med_display: str) -> str:
    severity = (finding.get("severity") or "moderate").lower()
    reason = _normalize(finding.get("clinical_reason"))
    pair = finding.get("pair_label") or finding.get("headline") or ""
    partner = _partner_from_pair(pair, med_display)
    med_token = _ingredient_token(med_display)
    partner_token = _ingredient_token(partner)

    if (
        {med_token, partner_token} & _ANTICOAGULANTS
        and {med_token, partner_token} & _CCB_TOKENS
    ):
        return "Moderate"

    if finding.get("finding_type") == "duplicate_therapy":
        return "Critical"
    if finding.get("headline") == "Contraindicated" or severity == "high":
        if _is_bleeding_interaction(med_token, partner_token, reason):
            return "Critical"
        if "hyperkalemia" in reason or finding.get("clinical_reason") == "Hyperkalemia":
            return "Critical"
        if finding.get("finding_type") in {"renal_impairment"} and severity == "high":
            return "Critical"
    if severity == "high" or _is_bleeding_interaction(med_token, partner_token, reason):
        return "Critical"
    if severity == "moderate":
        return "Moderate"
    if finding.get("finding_type") == "allergy_caution":
        return "Minor"
    return "Minor"


def build_interaction_item_copy(finding: dict, med_display: str) -> dict[str, str]:
    pair = finding.get("pair_label") or finding.get("headline") or ""
    partner = _partner_from_pair(pair, med_display)
    med_token = _ingredient_token(med_display)
    partner_token = _ingredient_token(partner)
    reason = sanitize_interaction_text(
        finding.get("clinical_reason") or "",
        pair_label=pair,
        med_display=med_display,
    )

    curated_id = finding.get("curated_pair_id") or ""
    if curated_id:
        clinical = (
            finding.get("clinical_reason")
            or finding.get("clinical_significance")
            or finding.get("evidence_summary")
            or reason
        )
        if clinical and not is_boilerplate_text(clinical):
            recommendation = clinical_recommendation_text({**finding, "display_name": med_display})
            steps = finding.get("recommendation_steps") or []
            if steps and not is_boilerplate_text(steps[0]):
                recommendation = steps[0]
            return {
                "problem": f"Concurrent use with {partner}" if partner else "Clinical interaction",
                "why_it_matters": clinical,
                "recommended_action": recommendation,
            }

    if finding.get("finding_type") == "duplicate_therapy":
        return {
            "problem": "Duplicate HMG-CoA reductase inhibitor therapy",
            "why_it_matters": (
                finding.get("clinical_reason")
                or "Concurrent statins rarely indicated and increase myopathy risk without added benefit."
            ),
            "recommended_action": (
                "STOP duplicate statin therapy; continue a single statin at guideline-appropriate intensity."
            ),
        }

    if not _med_in_pair(med_display, pair):
        return {
            "problem": f"Review concurrent therapy with {partner}" if partner else "Clinical interaction",
            "why_it_matters": reason or "This combination may change efficacy or toxicity.",
            "recommended_action": clinical_recommendation_text({**finding, "display_name": med_display}),
        }

    problem = f"Concurrent use with {partner}"
    why = reason or "Clinical interaction may change efficacy or toxicity."
    action = clinical_recommendation_text({**finding, "display_name": med_display})

    if (med_token in _ANTICOAGULANTS and partner_token in _STATIN_NAMES) or (
        partner_token in _ANTICOAGULANTS and med_token in _STATIN_NAMES
    ):
        problem = f"Concurrent use with {partner}"
        why = (
            "Statins may displace warfarin from protein binding or alter metabolism, "
            "increasing INR in some patients."
        )
        action = "Monitor INR when initiating, changing, or stopping statin therapy."

    elif (med_token in _ANTICOAGULANTS or partner_token in _ANTICOAGULANTS) and (
        med_token in _CCB_TOKENS or partner_token in _CCB_TOKENS
    ):
        problem = f"Concurrent use with {partner}"
        why = (
            "Calcium channel blockers may modestly affect warfarin metabolism in some patients; "
            "clinically significant interactions are uncommon."
        )
        action = "Monitor INR after dose changes; major bleeding risk is not expected from this combination alone."

    elif _is_bleeding_interaction(med_token, partner_token, reason) and (
        {med_token, partner_token} & _BLEEDING_PARTNERS
    ):
        problem = f"Concurrent {partner} and anticoagulant/antiplatelet use"
        why = "Major increase in GI bleeding and intracranial hemorrhage risk."
        if "ibuprofen" in partner_token or "ibuprofen" in med_token:
            action = (
                "Avoid ibuprofen when possible; prefer acetaminophen for analgesia. "
                "Monitor INR and bleeding symptoms if NSAID use is unavoidable."
            )
        elif "aspirin" in partner_token or "aspirin" in med_token:
            action = (
                "Avoid routine combination unless guideline-directed. "
                "Monitor for bleeding and educate on warning signs."
            )

    elif _is_inr_interaction(med_token, partner_token, reason):
        problem = f"Concurrent use with {partner}"
        why = "May increase anticoagulant effect and bleeding risk; monitor INR."
        action = action or f"Monitor INR when using {partner} with {med_display.split()[0]}."

    elif med_token in _STATIN_NAMES and partner_token in _STATIN_NAMES:
        problem = "Duplicate HMG-CoA reductase inhibitor therapy"
        why = "Concurrent statins rarely indicated and increase myopathy risk without added benefit."
        action = (
            "Verify whether one statin should be discontinued. Prefer a single evidence-based "
            "statin at an appropriate intensity for the patient."
        )

    elif "hyperkalemia" in reason.lower() or "potassium" in reason.lower():
        problem = f"Concurrent use with {partner}"
        why = "Combined RAAS blockade or potassium retention increases hyperkalemia risk."
        action = action or "Monitor potassium and renal function; avoid combination when K+ is elevated."

    elif med_token in _PPI_TOKENS or partner_token in _PPI_TOKENS:
        statin_token = med_token if med_token in _STATIN_NAMES else partner_token if partner_token in _STATIN_NAMES else None
        ppi_name = partner if partner_token in _PPI_TOKENS else med_display.split()[0]
        if statin_token in _CYP_SENSITIVE_STATINS:
            problem = f"Concurrent use with {partner}"
            why = (
                f"{ppi_name} inhibits CYP3A4 and may increase {statin_token} exposure, "
                "raising myopathy risk; do not exceed simvastatin 20 mg/day with strong CYP3A4 inhibitors."
            )
            action = "Use the lowest effective statin dose and monitor for muscle pain or CK elevation."
        elif statin_token and statin_token not in _CYP_SENSITIVE_STATINS:
            problem = f"Concurrent use with {partner}"
            why = (
                f"Clinically significant statin–PPI interaction is uncommon with {statin_token}; "
                "routine myopathy monitoring is usually sufficient."
            )
            action = "Continue if both agents are indicated; no routine dose adjustment required."
        elif med_token == "warfarin" or partner_token == "warfarin":
            problem = f"Concurrent use with {partner}"
            why = "CYP2C19 inhibition may reduce warfarin metabolism and increase anticoagulant effect."
            action = "Monitor INR when starting, stopping, or changing PPI dose."

    why = sanitize_interaction_text(why, pair_label=pair, med_display=med_display)
    return {
        "problem": problem,
        "why_it_matters": why,
        "recommended_action": action,
    }
