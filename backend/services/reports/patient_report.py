"""Plain-English patient-facing medication summary (third report tier)."""

from __future__ import annotations


from backend.services.reports.cost_optimization import format_medication_prices_lines
from backend.services.reports.substance_related_risk_report import patient_substance_related_risk_section


def _patient_action_key(text: str) -> str:
    """Normalize semantically duplicate patient-facing actions."""
    lower = (text or "").strip().lower()
    if "zolpidem" in lower or "sleep medicine" in lower:
        return "deprescribe_zolpidem"
    if "ibuprofen" in lower:
        return "stop_ibuprofen"
    if "duplicate" in lower and "statin" in lower:
        return "remove_duplicate_statin"
    if "sglt2" in lower or "empagliflozin" in lower:
        return "sglt2_discussion"
    return lower


def _canonical_patient_action(key: str) -> str | None:
    return {
        "deprescribe_zolpidem": "Discuss stopping zolpidem (sleep medicine)",
        "stop_ibuprofen": "Stop ibuprofen",
        "remove_duplicate_statin": "Remove duplicate statin",
        "sglt2_discussion": "Talk about an SGLT2 inhibitor for kidney protection",
    }.get(key)


def _plain_lab_summary(patient: dict | None, lab_assessment: dict | None) -> list[str]:
    lines: list[str] = []
    labs = dict((patient or {}).get("labs") or {})
    egfr = labs.get("egfr")
    if egfr is not None and float(egfr) < 60:
        lines.append(
            "Your kidneys are not working as well as they should. "
            f"Your kidney function score (eGFR) is {egfr:g}."
        )
    potassium = labs.get("potassium")
    if potassium is not None and float(potassium) >= 5.0:
        lines.append(
            f"Your potassium level is {potassium:g}, which is higher than usual. "
            "Some of your blood pressure medicines can raise potassium."
        )
    return lines


def _plain_cost_messages(
    cost_optimization_report: dict | None,
    score_simulations: list[dict] | None,
) -> list[str]:
    messages: list[str] = []
    cost_report = cost_optimization_report or {}
    monthly = cost_report.get("estimated_monthly_regimen_cost")
    if monthly is not None:
        messages.append(
            f"Your medicines may cost about ${monthly:g} per month at cash/generic prices "
            "(this is an estimate, not your insurance copay)."
        )

    for opportunity in cost_report.get("opportunities") or []:
        issue = (opportunity.get("issue") or "").lower()
        med = opportunity.get("medication") or "a medicine"
        if "duplicate statin" in issue:
            messages.append(
                "You may be paying for two cholesterol medicines when one is usually enough. "
                "Ask your doctor if stopping one could save money and reduce side effects."
            )
        elif "deprescribing" in issue and "zolpidem" in med.lower():
            messages.append(
                "If you no longer need your sleep medicine, stopping it could lower your "
                "monthly costs and reduce fall risk."
            )
        elif "sglt2" in issue or "diabetes regimen" in med.lower():
            messages.append(
                "A different diabetes medicine might cost more each month but could better "
                "protect your kidneys and heart. Ask whether the health benefit is worth the cost."
            )

    sims = score_simulations or []
    if sims:
        best = max(sims, key=lambda item: item.get("projected_monthly_cost_savings") or 0)
        savings = best.get("projected_monthly_cost_savings")
        if savings and savings > 0:
            messages.append(
                f"If your doctor makes the recommended changes, your estimated monthly "
                f"medicine cost could drop by about ${savings:g}."
            )

    return list(dict.fromkeys(messages))[:4]


def _message_theme(text: str) -> str | None:
    lower = (text or "").lower()
    if "bleeding" in lower:
        return "bleeding_risk"
    if "duplicate" in lower and "cholesterol" in lower:
        return "duplicate_statin"
    if "kidney" in lower and ("diabetes" in lower or "egfr" in lower):
        return "renal_diabetes"
    if "sleep" in lower or "zolpidem" in lower:
        return "sleep_fall"
    return None


def _plain_priority(action: dict) -> str | None:
    tier = action.get("tier") or ""
    text = action.get("action") or ""
    med = action.get("medication") or ""
    if not text:
        return None
    lower = text.lower()
    med_l = (med or "").lower()
    if "allerg" in lower or "allerg" in med_l:
        label = med or "this medicine"
        if "anaphylaxis" in lower or "anaphylaxis" in med_l:
            return (
                f"You reported a severe allergy and are taking {label}. "
                "This needs immediate discussion with your clinician."
            )
        return (
            f"One of your medicines may conflict with a reported allergy ({label}). "
            "Ask your doctor or pharmacist to review this before the next dose when possible."
        )
    if "duplicate" in text.lower() or "duplicate" in med.lower():
        return (
            "You are taking two cholesterol medicines in the same class. "
            "Your doctor should check whether one can be stopped."
        )
    if "ibuprofen" in text.lower() or "nsaid" in text.lower():
        return (
            "Your pain medicine and blood thinner together increase bleeding risk. "
            "Ask your doctor about safer alternatives such as acetaminophen."
        )
    if "metformin" in text.lower() and "egfr" in text.lower():
        return (
            "Because your kidneys are not working as well, your diabetes medicine "
            "may need a lower dose. Your doctor should review the amount you take."
        )
    if "sglt2" in text.lower():
        return (
            "Guidelines suggest a kidney-protective diabetes medicine may help people "
            "with diabetes and kidney disease. Ask your doctor if this is right for you."
        )
    if "zolpidem" in text.lower() or "deprescrib" in text.lower():
        return (
            "Sleep medicines can increase fall risk in older adults. "
            "Talk with your doctor about whether you still need this medicine."
        )
    lower = text.lower()
    if any(term in lower for term in (
        "coadministration", "cyp", "inhibit", "avoid ", "monitor inr",
        "protein binding", "myopathy", "pharmacologic",
    )):
        if "statin" in lower or "atorvastatin" in lower or "simvastatin" in lower:
            return "You may be taking two cholesterol medicines that are not safe together."
        if "warfarin" in lower or "bleeding" in lower or "anticoagulant" in lower:
            return "Some of your medicines may not be safe together and could increase bleeding risk."
        return "Some of your medicines may not be safe together. Ask your doctor to review them."
    if "review " in lower and len(text) > 120:
        return f"Your doctor should review {med or 'this medicine'} for safety."
    return None


def _display_med_name(value: str | None) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    primary = text.split("+")[0].split(",")[0].split("/")[0].strip()
    if not primary:
        return None
    if primary.isupper() and len(primary) <= 6:
        return primary
    return primary[:1].upper() + primary[1:]


def _question_from_review_finding(item: dict) -> str | None:
    """Turn an engine finding/action into a patient question about that medicine."""
    med = _display_med_name(item.get("medication") or item.get("display_name"))
    if not med:
        return None
    blob = " ".join(
        str(item.get(key) or "")
        for key in ("action", "reason", "recommendation", "headline", "category", "finding_type")
    ).lower()

    if "allerg" in blob and ("anaphylaxis" in blob or "severe" in blob or "hypersensitiv" in blob):
        return (
            f"Should I still be taking {med} if I previously experienced anaphylaxis "
            "to this medication class?"
        )
    if "pregnan" in blob:
        return f"Why is {med} a concern in pregnancy?"
    if "breastfeed" in blob or "lactation" in blob:
        return f"Is {med} safe while breastfeeding?"
    if "interaction" in blob or "+" in str(item.get("medication") or ""):
        return f"Should I keep taking {med} with my other medicines?"
    if "allerg" in blob:
        return f"What should I know about the allergy concern with {med}?"
    if any(token in blob for token in ("egfr", "renal", "kidney", "creatinine")):
        return f"Does my kidney function change how I should take {med}?"
    if any(token in blob for token in ("hepatic", "liver", "ast", "alt", "transaminase")):
        return f"Do my liver tests change how I should take {med}?"
    if any(token in blob for token in ("stop", "avoid", "discontinue", "hold", "do not use")):
        return f"Should I ask about stopping or changing {med}?"
    if "duplicate" in blob:
        return f"Do I still need more than one medicine like {med}?"
    return f"What should I ask my doctor about {med}?"


def _personalized_doctor_questions(
    *,
    patient: dict | None,
    executive_summary: dict | None,
    medication_optimization_plan: dict | None,
    recommended_regimen: dict | None = None,
    recommendation_registry: dict | None = None,
    cost_optimization_report: dict | None = None,
) -> list[str]:
    """
    Build doctor questions from this review's findings, medicines, and costs.

    Does not use hardcoded drug-pair questionnaires. DailyMed/engine findings
    already on the case are the source of truth for what to ask about.
    """
    questions: list[str] = []
    seen: set[str] = set()

    def add(question: str | None) -> None:
        if not question:
            return
        normalized = question.strip().lower()
        if normalized and normalized not in seen:
            seen.add(normalized)
            questions.append(question.strip())

    finding_items: list[dict] = []

    exec_summary = executive_summary or {}
    plan = medication_optimization_plan or {}
    for item in exec_summary.get("top_priorities") or []:
        if isinstance(item, dict):
            finding_items.append(item)
    for item in plan.get("action_plan") or []:
        if isinstance(item, dict):
            finding_items.append(item)
    for item in (recommended_regimen or {}).get("changes") or []:
        if isinstance(item, dict):
            finding_items.append(item)
    for item in (recommendation_registry or {}).get("recommendations") or []:
        if not isinstance(item, dict):
            continue
        action = item.get("action") if isinstance(item.get("action"), dict) else {}
        finding_items.append({
            "medication": item.get("medication"),
            "action": action.get("display") or item.get("title") or item.get("action"),
            "reason": item.get("reason"),
            "category": item.get("category") or item.get("finding_type"),
        })
    for item in (plan.get("interaction_catalog") or {}).get("interactions") or []:
        if not isinstance(item, dict):
            continue
        finding_items.append({
            "medication": item.get("pair_label") or item.get("medication"),
            "action": item.get("outcome") or item.get("summary") or "interaction",
            "reason": item.get("clinical_effect") or item.get("management"),
            "category": "interaction",
            "finding_type": item.get("finding_type") or "interaction",
        })

    for item in finding_items:
        if len(questions) >= 4:
            break
        add(_question_from_review_finding(item))

    cost_report = cost_optimization_report or {}
    prices = [
        item for item in (cost_report.get("medication_prices") or [])
        if isinstance(item, dict) and item.get("estimated_monthly_cost") is not None
    ]
    prices.sort(key=lambda item: float(item.get("estimated_monthly_cost") or 0), reverse=True)
    if prices:
        top = _display_med_name(prices[0].get("medication"))
        if top and len(prices) > 1:
            add(f"How much does {top} cost compared with my other medicines?")
        elif top:
            add(f"How much does {top} cost each month?")
        else:
            add("How much do my medicines cost each month?")
    elif cost_report.get("estimated_monthly_regimen_cost") is not None:
        add("How much do my medicines cost each month?")

    # Neutral fallbacks — no assumed drug class (diabetes, blood thinner, etc.).
    defaults = [
        "Are all of my medicines still necessary?",
        "Should any doses be lower because of my kidneys or liver?",
        "Is there a safer or simpler option for any of my medicines?",
    ]
    for question in defaults:
        if len(questions) >= 6:
            break
        add(question)

    return questions[:6]


def _top_priorities_today(
    *,
    executive_summary: dict | None,
    medication_optimization_plan: dict | None,
    recommended_regimen: dict | None = None,
    limit: int = 3,
) -> list[str]:
    """Plain-language top priorities patients can remember today."""
    priorities: list[str] = []
    seen: set[str] = set()

    def add(text: str) -> None:
        key = _patient_action_key(text)
        if key and key not in seen and len(priorities) < limit:
            seen.add(key)
            priorities.append(_canonical_patient_action(key) or text)

    change_map = {
        "ibuprofen": "Stop ibuprofen",
        "simvastatin": "Remove duplicate statin",
        "glipizide": "Talk about switching to an SGLT2 inhibitor (e.g., empagliflozin)",
        "zolpidem": "deprescribe_zolpidem",
    }
    for change in (recommended_regimen or {}).get("changes") or []:
        med = (change.get("medication") or "").lower().split()[0]
        if med in change_map:
            add(change_map[med])

    for action in (executive_summary or {}).get("top_priorities") or []:
        text = f"{action.get('action') or ''} {action.get('medication') or ''}".lower()
        if "ibuprofen" in text:
            add("Stop ibuprofen")
        elif "duplicate" in text and "statin" in text:
            add("Remove duplicate statin")
        elif "sglt2" in text or "glipizide" in text or "empagliflozin" in text:
            add("Talk about switching to an SGLT2 inhibitor (e.g., empagliflozin)")
        elif "zolpidem" in text:
            add("deprescribe_zolpidem")

    for row in (recommended_regimen or {}).get("regimen_plan") or []:
        med = (row.get("medication") or "").lower().split()[0]
        action = (row.get("action") or "").lower()
        if med == "aspirin" and "confirm" in action:
            add("Confirm whether aspirin with warfarin is still needed")

    return priorities[:limit]


def _change_timeline_buckets(
    *,
    recommended_regimen: dict | None = None,
    executive_summary: dict | None = None,
    recommendation_registry: dict | None = None,
) -> dict[str, list[str]]:
    """Bucket regimen changes into today / next week / later for patients."""
    if recommendation_registry:
        return _timeline_from_registry(recommendation_registry)

    today: list[str] = []
    next_week: list[str] = []
    later: list[str] = []
    seen: set[str] = set()

    def add(bucket: list[str], text: str) -> None:
        key = _patient_action_key(text)
        if key and key not in seen:
            seen.add(key)
            bucket.append(_canonical_patient_action(key) or text)

    for row in (recommended_regimen or {}).get("regimen_plan") or []:
        med = row.get("medication") or "Medication"
        action = (row.get("action") or "").lower()
        token = med.lower().split()[0]
        dose = row.get("dose_change") or row.get("target_dose") or ""

        if action in {"stop", "replace", "deprescribe"}:
            if token in {"ibuprofen", "simvastatin"}:
                add(today, f"Stop {med}" if action == "stop" else f"Avoid {med}")
            elif token == "zolpidem":
                add(later, "deprescribe_zolpidem")
            else:
                add(today, f"{action.title()} {med}")
        elif action in {"temporarily hold", "hold"}:
            add(today, f"Hold {med}")
        elif action == "reduce":
            detail = f" ({dose})" if dose else ""
            add(next_week, f"Lower dose of {med}{detail}")
        elif action in {"confirm indication", "confirm"}:
            add(next_week, f"Confirm whether you still need {med}")
        elif action == "review":
            add(next_week, f"Review {med} with your doctor")
        elif action == "add":
            add(later, f"Ask about adding {med}")
        elif action in {"switch"}:
            add(later, f"Discuss switching {med}")

    for change in (recommended_regimen or {}).get("changes") or []:
        med = change.get("medication") or ""
        action = (change.get("action") or "").lower()
        token = med.lower().split()[0]
        if action == "switch" and token == "glipizide":
            add(later, "Discuss switching to an SGLT2 inhibitor (e.g., empagliflozin)")
        if action == "deprescribe" and token == "zolpidem":
            add(later, "deprescribe_zolpidem")

    for action in (executive_summary or {}).get("top_priorities") or []:
        text = f"{action.get('action') or ''} {action.get('medication') or ''}".lower()
        if "ibuprofen" in text:
            add(today, "Stop ibuprofen")
        elif "duplicate" in text and "statin" in text:
            add(today, "Remove duplicate statin")
        elif "sglt2" in text or "empagliflozin" in text:
            add(later, "Talk about an SGLT2 inhibitor for kidney protection")

    return {
        "today": today[:4],
        "next_week": next_week[:4],
        "later": later[:4],
    }


def _timeline_from_registry(registry: dict | None) -> dict[str, list[str]]:
    bucket_map = {"day0": "today", "week1": "next_week", "month3": "later"}
    timeline = {"today": [], "next_week": [], "later": []}
    for rec in (registry or {}).get("recommendations") or []:
        if rec.get("type") not in {"medication_change", "monitoring"}:
            continue
        key = bucket_map.get(rec.get("timeline_bucket") or "week1", "next_week")
        summary = (rec.get("action") or {}).get("display") or rec.get("title") or "Review medication"
        line = f"{rec.get('id')} — {summary}"
        if line not in timeline[key]:
            timeline[key].append(line)
    for bucket in timeline:
        timeline[bucket] = timeline[bucket][:5]
    return timeline


def build_patient_report(
    *,
    patient: dict | None = None,
    lab_assessment: dict | None = None,
    executive_summary: dict | None = None,
    medication_optimization_plan: dict | None = None,
    score_simulations: list[dict] | None = None,
    cost_optimization_report: dict | None = None,
    recommended_regimen: dict | None = None,
    recommendation_registry: dict | None = None,
    clinical_recommendations_report: dict | None = None,
    substance_related_risk_report: dict | None = None,
) -> dict:
    exec_summary = executive_summary or {}
    plan = medication_optimization_plan or {}
    priorities = exec_summary.get("top_priorities") or plan.get("action_plan") or []

    key_messages: list[str] = []
    seen_themes: set[str] = set()
    key_messages.extend(_plain_lab_summary(patient, lab_assessment))

    for action in priorities[:5]:
        plain = _plain_priority(action)
        if not plain:
            continue
        theme = _message_theme(plain)
        if theme and theme in seen_themes:
            continue
        if theme:
            seen_themes.add(theme)
        if plain not in key_messages:
            key_messages.append(plain)

    cost_messages = _plain_cost_messages(cost_optimization_report, score_simulations)
    for message in cost_messages:
        if message not in key_messages:
            key_messages.append(message)

    for item in (clinical_recommendations_report or {}).get("governed", {}).get("patient") or []:
        summary = item.get("summary")
        if not summary:
            continue
        evidence = item.get("evidence") or []
        has_url = any(
            str(ev.get("reference_url") or ev.get("url") or "").startswith("http")
            for ev in evidence
        )
        legacy_url = str((item.get("legacyAlternative") or {}).get("reference_url") or "")
        if not has_url and not legacy_url.startswith("http"):
            continue
        if summary not in key_messages:
            key_messages.append(summary)

    if not key_messages:
        key_messages.append(
            "Your doctor should review your medicines to make sure each one is still "
            "needed and dosed safely for your health conditions."
        )

    score = exec_summary.get("optimization_score")
    score_note = None
    if score is not None:
        score_note = (
            f"Your current medication optimization score is {score:g} out of 100. "
            "Higher scores mean fewer safety concerns."
        )

    improvement_note = None
    sims = score_simulations or []
    if sims:
        best = max(sims, key=lambda item: item.get("projected_score") or 0)
        if best.get("projected_score") and score is not None:
            improvement_note = (
                f"If your doctor follows key recommendations (for example: {best.get('label', 'medication changes')}), "
                f"your score could improve to about {best['projected_score']:g}."
            )
            savings = best.get("projected_monthly_cost_savings")
            if savings and savings > 0:
                improvement_note += (
                    f" Estimated monthly medicine costs could decrease by about ${savings:g}."
                )

    cost_note = None
    monthly = (cost_optimization_report or {}).get("estimated_monthly_regimen_cost")
    medication_prices = (cost_optimization_report or {}).get("medication_prices") or []
    cheaper_alternatives = (cost_optimization_report or {}).get("cheaper_alternatives") or {}
    if monthly is not None:
        cost_note = (
            f"Estimated cash-price medicine cost: about ${monthly:g}/month "
            "(Cost Plus list price before shipping). "
            "Your actual insurance copay may differ."
        )

    return {
        "title": "Your Medication Summary",
        "audience": "patient",
        "reading_level": "plain_language",
        "score_note": score_note,
        "cost_note": cost_note,
        "medication_prices": medication_prices,
        "cheaper_alternatives": cheaper_alternatives or None,
        "improvement_note": improvement_note,
        "key_messages": key_messages,
        "top_priorities_today": _top_priorities_today(
            executive_summary=exec_summary,
            medication_optimization_plan=plan,
            recommended_regimen=recommended_regimen,
        ),
        "change_timeline": _change_timeline_buckets(
            recommended_regimen=recommended_regimen,
            executive_summary=exec_summary,
            recommendation_registry=recommendation_registry,
        ),
        "questions_for_your_doctor": _personalized_doctor_questions(
            patient=patient,
            executive_summary=exec_summary,
            medication_optimization_plan=plan,
            recommended_regimen=recommended_regimen,
            recommendation_registry=recommendation_registry,
            cost_optimization_report=cost_optimization_report,
        ),
        "substance_related_risk": patient_substance_related_risk_section(
            substance_related_risk_report
        ),
    }


def format_patient_report_text(report: dict) -> str:
    lines = [
        report.get("title", "Your Medication Summary"),
        "=" * len(report.get("title", "Your Medication Summary")),
        "",
        "This summary is written in plain language to help you talk with your doctor.",
        "",
    ]
    if report.get("score_note"):
        lines.append(report["score_note"])
        lines.append("")
    if report.get("cost_note"):
        lines.append(report["cost_note"])
        lines.append("")
    timeline = report.get("change_timeline") or {}
    timeline_items = {
        item.strip().lower()
        for bucket in ("today", "next_week", "later")
        for item in (timeline.get(bucket) or [])
    }
    today = report.get("top_priorities_today") or []
    if today and not timeline_items:
        lines.append("Top 3 priorities today")
        for index, item in enumerate(today, start=1):
            lines.append(f"  {index}. {item}")
        lines.append("")
    elif today and timeline_items:
        filtered = [
            item for item in today
            if item.strip().lower() not in timeline_items
            and not any(
                item.strip().lower() in existing or existing in item.strip().lower()
                for existing in timeline_items
            )
        ]
        if filtered:
            lines.append("Top priorities today")
            for index, item in enumerate(filtered[:3], start=1):
                lines.append(f"  {index}. {item}")
            lines.append("")

    if any(timeline.get(bucket) for bucket in ("today", "next_week", "later")):
        lines.append("Your medication plan")
        lines.append("")
        if timeline.get("today"):
            lines.append("What changes TODAY")
            for item in timeline["today"]:
                lines.append(f"  • {item}")
            lines.append("")
        if timeline.get("next_week"):
            lines.append("What changes NEXT WEEK")
            for item in timeline["next_week"]:
                lines.append(f"  • {item}")
            lines.append("")
        if timeline.get("later"):
            lines.append("What changes LATER")
            for item in timeline["later"]:
                lines.append(f"  • {item}")
            lines.append("")
    price_lines = format_medication_prices_lines(
        report.get("medication_prices"),
        patient_facing=True,
    )
    if price_lines:
        lines.extend(price_lines)
        lines.append("")
    if report.get("key_messages"):
        lines.append("What you should know")
        for msg in report["key_messages"]:
            lines.append(f"  • {msg}")
        lines.append("")
    if report.get("improvement_note"):
        lines.append(report["improvement_note"])
        lines.append("")
    questions = report.get("questions_for_your_doctor") or []
    if questions:
        lines.append("Questions to ask your doctor")
        for q in questions:
            lines.append(f"  • {q}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
