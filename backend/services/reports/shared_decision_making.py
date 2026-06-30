"""Shared decision-making blocks for major regimen recommendations."""

from __future__ import annotations

from backend.services.reports.evidence_provenance import (
    build_evidence_summary,
    compute_recommendation_confidence,
    dedupe_strings,
)
from backend.services.reports.evidence_objects import dedupe_evidence_source_names


def _generic_token(text: str | None) -> str:
    token = (text or "").strip().lower()
    return token.split()[0] if token else ""


_RECOMMENDATION_PROFILES: dict[str, dict] = {
    "glipizide": {
        "title": "Switch Glipizide to SGLT2 Inhibitor",
        "benefits": [
            "Less hypoglycemia",
            "Kidney protection",
            "Heart protection",
        ],
        "risks": [
            "Higher cost",
            "Genital infections",
            "Volume depletion",
        ],
        "alternatives": [
            "Empagliflozin",
            "Dapagliflozin",
            "DPP-4 inhibitor (if SGLT2 not tolerated)",
        ],
        "patient_considerations": [
            "Insurance coverage",
            "Out-of-pocket cost",
            "Patient preferences",
            "Monitoring plan (eGFR, volume status)",
            "Sick-day rules during acute illness (hold SGLT2 inhibitor if dehydrated or vomiting)",
        ],
        "decision_points": [
            "Confirm eGFR supports SGLT2 use",
            "Counsel on genital mycotic infection prevention",
            "Discuss cost vs sulfonylurea benefit trade-off",
            "Counsel on temporarily holding during acute illness (sick-day rules)",
        ],
        "evidence_strength": "★★★★★",
        "confidence": "High",
        "time_to_benefit": "3 months",
        "evidence_tier": "Society guideline",
        "evidence_basis": [
            {
                "source": "ADA Standards of Care",
                "source_type": "guideline",
                "recommendation_ref": "Recommendation 11.5",
                "evidence_grade": "A",
                "confidence": "high",
            },
            {
                "source": "KDIGO diabetes in CKD guideline",
                "source_type": "guideline",
                "confidence": "high",
            },
        ],
    },
    "ibuprofen": {
        "title": "Stop Ibuprofen (Anticoagulated Patient)",
        "benefits": [
            "Lower GI bleeding risk",
            "Reduced anticoagulation instability",
            "Fewer emergency visits",
        ],
        "risks": [
            "Less effective analgesia for pain flares",
            "Need alternative pain strategy",
        ],
        "alternatives": [
            "Topical NSAID (if localized pain)",
            "Non-pharmacologic pain measures",
        ],
        "patient_considerations": [
            "Pain control preferences",
            "Functional goals",
            "History of GI bleeding",
        ],
        "decision_points": [
            "Confirm analgesic indication and severity",
            "Set plan if pain recurs",
            "Reinforce bleeding warning signs",
        ],
        "evidence_strength": "★★★★★",
        "confidence": "High",
        "time_to_benefit": "Immediate",
        "evidence_tier": "Society guideline",
        "evidence_basis": [
            {
                "source": "FDA DailyMed",
                "source_type": "label",
                "section": "drug_interactions",
                "confidence": "high",
            },
            {
                "source": "ACC/AHA antithrombotic guidance",
                "source_type": "guideline",
                "confidence": "high",
            },
            {
                "source": "Lexicomp interaction monograph",
                "source_type": "guideline",
                "confidence": "high",
            },
        ],
    },
    "simvastatin": {
        "title": "Stop Duplicate Statin (Simvastatin)",
        "benefits": [
            "Lower myopathy risk",
            "Reduced drug–drug interaction burden",
            "Simpler regimen",
        ],
        "risks": [
            "Potential LDL drift if remaining statin under-dosed",
            "Need lipid reassessment",
        ],
        "alternatives": [
            "Continue single high-intensity statin (e.g., atorvastatin)",
            "Intensify remaining statin if LDL above goal",
        ],
        "patient_considerations": [
            "Statin intolerance history",
            "Lipid goals and ASCVD risk",
            "Hepatic impairment",
        ],
        "decision_points": [
            "Confirm which statin to retain",
            "Recheck lipid panel in 6–12 weeks",
            "Review CYP3A4 interacting drugs",
        ],
        "evidence_strength": "★★★★☆",
        "confidence": "High",
        "time_to_benefit": "30 days",
        "evidence_tier": "Society guideline",
    },
    "zolpidem": {
        "title": "Deprescribe Zolpidem",
        "benefits": [
            "Lower fall risk",
            "Less cognitive impairment",
            "Reduced sedation-related adverse events",
        ],
        "risks": [
            "Rebound insomnia",
            "Short-term sleep disruption",
        ],
        "alternatives": [
            "Sleep hygiene counseling",
            "CBT-I",
            "Treat underlying contributors (pain, nocturia)",
        ],
        "patient_considerations": [
            "Sleep quality goals",
            "Fall history",
            "Caregiver concerns",
        ],
        "decision_points": [
            "Agree on taper schedule",
            "Set follow-up for sleep reassessment",
            "Discuss non-drug sleep strategies",
        ],
        "evidence_strength": "★★★★☆",
        "confidence": "High",
        "time_to_benefit": "30 days",
        "evidence_tier": "Society guideline",
    },
}


def _profile_for_change(change: dict) -> dict | None:
    medication = _generic_token(change.get("medication"))
    replacement = _generic_token(change.get("replacement"))
    action = (change.get("action") or "").lower()

    if medication in _RECOMMENDATION_PROFILES and action in {"stop", "replace", "switch", "deprescribe"}:
        profile = dict(_RECOMMENDATION_PROFILES[medication])
        if replacement and replacement not in {"continue", "add"}:
            replacement_text = (change.get("replacement") or "").strip()
            if replacement_text:
                profile["alternatives"] = dedupe_strings([replacement_text, *profile["alternatives"]])
        profile["rationale"] = change.get("rationale") or change.get("reason") or ""
        return profile

    if action == "switch" and replacement in {"empagliflozin", "dapagliflozin", "canagliflozin"}:
        profile = dict(_RECOMMENDATION_PROFILES["glipizide"])
        profile["title"] = f"Switch Glipizide to {replacement.title()}"
        profile["alternatives"] = dedupe_strings([replacement.title(), "Dapagliflozin", "Sitagliptin"])
        profile["rationale"] = change.get("rationale") or ""
        return profile

    return None


def build_shared_decision_making_from_registry(registry: dict | None) -> dict:
    recommendations: list[dict] = []
    for rec in (registry or {}).get("recommendations") or []:
        if rec.get("type") != "medication_change":
            continue
        token = (rec.get("medication_token") or "").lower()
        profile = _RECOMMENDATION_PROFILES.get(token) or {}
        recommendations.append({
            "recommendation_id": rec.get("id"),
            "medication": rec.get("medication"),
            "action": (rec.get("action") or {}).get("verb"),
            "title": rec.get("title"),
            "rationale": rec.get("reason") or "",
            "benefits": rec.get("expected_benefits") or (
                [rec["expected_benefit"]] if rec.get("expected_benefit") else profile.get("benefits") or []
            ),
            "risks": rec.get("risks_if_ignored") or profile.get("risks") or (
                [rec["risk_if_ignored"]] if rec.get("risk_if_ignored") else []
            ),
            "alternatives": dedupe_strings(rec.get("alternatives") or profile.get("alternatives") or []),
            "patient_considerations": profile.get("patient_considerations") or [],
            "decision_points": profile.get("decision_points") or [],
            "evidence_summary": {"sources": [
                {"name": source, "stars": "★★★★★"}
                for source in dedupe_evidence_source_names(rec.get("evidence_collapsed") or [])[:6]
            ]},
            "time_to_benefit": profile.get("time_to_benefit") or rec.get("urgency"),
            "recommendation_confidence": rec.get("confidence") or {},
            "priority": rec.get("priority"),
            "urgency": rec.get("urgency"),
            "follow_up_tasks": rec.get("follow_up_tasks") or rec.get("enables") or [],
        })

    recommendations.sort(
        key=lambda item: (
            {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}.get(item.get("priority") or "Low", 9),
            item.get("id") or "",
        ),
    )

    return {
        "title": "Shared Decision Making",
        "recommendations": recommendations,
    }


def build_shared_decision_making_report(
    recommended_regimen: dict | None,
    *,
    recommendation_registry: dict | None = None,
) -> dict:
    if recommendation_registry:
        return build_shared_decision_making_from_registry(recommendation_registry)

    recommendations: list[dict] = []
    for change in (recommended_regimen or {}).get("changes") or []:
        profile = _profile_for_change(change)
        if not profile:
            continue
        evidence_items = list(profile.get("evidence_basis") or [{
            "source": profile.get("evidence_tier") or "Society guideline",
            "source_type": "guideline",
            "evidence_level": "guideline",
        }])
        summary = build_evidence_summary(evidence_items)
        recommendation = compute_recommendation_confidence(evidence_items)
        recommendations.append({
            "medication": change.get("medication"),
            "action": change.get("action"),
            "title": profile["title"],
            "rationale": profile.get("rationale") or change.get("rationale") or "",
            "benefits": profile["benefits"],
            "risks": profile["risks"],
            "alternatives": dedupe_strings(profile["alternatives"]),
            "patient_considerations": profile["patient_considerations"],
            "decision_points": profile["decision_points"],
            "evidence_summary": summary,
            "time_to_benefit": profile["time_to_benefit"],
            "recommendation_confidence": recommendation,
        })

    return {
        "title": "Shared Decision Making",
        "recommendations": recommendations,
    }


def format_shared_decision_making_text(report: dict) -> str:
    if not report or not report.get("recommendations"):
        return ""

    title = report.get("title", "Shared Decision Making")
    lines = [title, "=" * len(title), ""]

    for item in report["recommendations"]:
        rec_id = item.get("recommendation_id")
        title_line = item.get("title") or item.get("medication") or "Recommendation"
        if rec_id:
            lines.append(f"{rec_id} — {title_line}")
        else:
            lines.append(title_line)
        lines.append("")
        if item.get("rationale"):
            lines.append(f"Rationale: {item['rationale']}")
            lines.append("")

        lines.append("Benefits")
        lines.append("↓")
        for benefit in item.get("benefits") or []:
            lines.append(f"  • {benefit}")
        lines.append("")

        risks = item.get("risks") or []
        if risks:
            lines.append("Risks")
            lines.append("↓")
            for risk in risks:
                lines.append(f"  • {risk}")
            lines.append("")

        alternatives = dedupe_strings(item.get("alternatives") or [])
        if alternatives:
            lines.append("Alternatives")
            for alternative in alternatives:
                lines.append(f"  • {alternative}")
            lines.append("")

        topics = item.get("patient_considerations") or []
        if topics:
            lines.append("Patient Discussion")
            lines.append("↓")
            for topic in topics:
                lines.append(f"  • {topic}")
            lines.append("")

        follow = item.get("follow_up_tasks") or []
        if follow:
            lines.append(f"Follow-up tasks: {', '.join(follow)}  (see Recommendation Registry)")
            lines.append("")

        decision_points = item.get("decision_points") or []
        if decision_points and not follow:
            lines.append("Shared decision points")
            for point in decision_points:
                lines.append(f"  • {point}")
            lines.append("")

        collapsed = dedupe_evidence_source_names([
            source.get("name") for source in (item.get("evidence_summary") or {}).get("sources") or []
            if source.get("name")
        ])
        if collapsed:
            lines.append(f"Evidence: {' · '.join(collapsed)}")
            lines.append("")

        confidence = item.get("recommendation_confidence") or {}
        if confidence.get("percent") is not None:
            lines.append(f"Confidence: {confidence['percent']:g}% ({confidence.get('label') or ''})")
            lines.append("")

        lines.append(f"Expected time to benefit: {item.get('time_to_benefit') or 'Varies'}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
