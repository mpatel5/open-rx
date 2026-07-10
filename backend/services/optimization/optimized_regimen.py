"""Build a suggested optimized medication regimen with per-drug actions and reasons."""

from __future__ import annotations

from backend.services.reports.reasoning_chain import (
    build_global_reasoning_graph,
    build_reasoning_chain,
    format_global_reasoning_graph_text,
)


def _med_display(med: dict) -> str:
    return med.get("raw_name") or med.get("generic_name") or "Medication"


def _generic(med: dict) -> str:
    token = (med.get("generic_name") or med.get("raw_name") or "").strip().lower()
    return token.split()[0] if token else ""


def _current_dose_text(med: dict) -> str | None:
    raw = (med.get("raw_name") or med.get("generic_name") or "").strip()
    parts = raw.split(maxsplit=1)
    return parts[1] if len(parts) > 1 else None


def _executable_row(
    med: dict,
    action: str,
    reason: str,
    *,
    target_dose: str | None = None,
    patient: dict | None = None,
    data_limited: bool = False,
) -> dict:
    current_dose = _current_dose_text(med)
    row = {
        "medication": _med_display(med),
        "action": action,
        "reason": reason,
        "current_dose": current_dose,
        "target_dose": target_dose,
    }
    if data_limited:
        row["data_limited"] = True
    if current_dose and target_dose and action.lower() in {"reduce", "adjust"}:
        row["dose_change"] = f"{current_dose} → {target_dose}"
    return _attach_plan_metadata(row, patient=patient)


def _title_case(token: str) -> str:
    return token.strip().title() if token else ""


def _conditions_blob(optimization_report: dict | None) -> str:
    return " ".join(
        str(value).lower()
        for value in (optimization_report or {}).get("patient_conditions") or []
    )


def _plan_evidence(
    action: str,
    generic: str,
    reason: str,
    *,
    data_limited: bool = False,
) -> tuple[str, str]:
    action_l = (action or "").lower()
    reason_l = (reason or "").lower()
    # Recommendation exists because required data is missing — label it as such
    # so it is never confused with an evidence-based clinical recommendation.
    # The explicit flag is authoritative; the reason-text markers are a fallback
    # for rows built outside the data-limited action generators.
    if data_limited or any(
        marker in reason_l for marker in ("unable to", "not documented", "no recent")
    ):
        return "OpenRx Clinical Assessment", "Low"
    if action_l == "add" and generic in {"empagliflozin", "dapagliflozin", "canagliflozin"}:
        return "ADA/KDIGO", "High"
    if action_l == "stop" and "duplicate statin" in reason_l:
        return "ACC/AHA / FDA labeling", "High"
    if action_l in {"replace", "switch"} and "bleeding" in reason_l:
        return "ACC/AHA antithrombotic guidance", "High"
    if action_l == "deprescribe" and "beers" in reason_l:
        return "AGS Beers Criteria", "High"
    if action_l == "continue" and generic == "warfarin":
        return "ACC/AHA / CHA₂DS₂-VASc", "High"
    if action_l == "reduce" and generic == "metformin":
        return "FDA renal dosing", "High"
    if action_l == "review":
        return "Clinical review", "Moderate"
    if action_l in {"confirm indication", "confirm"}:
        return "ACC/AHA antithrombotic guidance", "Moderate"
    if action_l in {"temporarily hold", "hold"}:
        return "FDA labeling / Clinical review", "Moderate"
    if action_l == "deprescribe":
        return "Beers / Clinical review", "Moderate"
    return "Guideline / Clinical review", "Moderate"


def _attach_plan_metadata(row: dict, *, patient: dict | None = None) -> dict:
    generic = (row.get("medication") or "").lower().split()[0]
    evidence, confidence = _plan_evidence(
        row.get("action") or "",
        generic,
        row.get("reason") or "",
        data_limited=bool(row.get("data_limited")),
    )
    enriched = dict(row)
    enriched["evidence"] = evidence
    enriched["confidence"] = confidence
    if "ADA/KDIGO" in evidence or "ACC/AHA" in evidence or "Beers" in evidence:
        enriched["evidence_tier"] = "Society guideline"
    elif evidence == "FDA renal dosing":
        enriched["evidence_tier"] = "FDA labeling"
    elif evidence == "OpenRx Clinical Assessment":
        enriched["evidence_tier"] = "Data-limited review"
        enriched["assessment_limited"] = True
        enriched["evidence_note"] = (
            "Recommendation generated because required patient information is unavailable."
        )
    else:
        enriched["evidence_tier"] = "Clinical review"
    enriched["reasoning_chain"] = build_reasoning_chain(
        generic=generic,
        action=row.get("action") or "",
        patient=patient,
        target_dose=row.get("target_dose"),
        reason=row.get("reason"),
    )
    return enriched


_RENAL_MONITORED = {
    "lisinopril", "enalapril", "ramipril", "benazepril", "losartan", "valsartan",
    "olmesartan", "spironolactone", "eplerenone", "allopurinol", "metformin",
    "gabapentin", "pregabalin", "dabigatran", "rivaroxaban", "apixaban",
    "hydrochlorothiazide", "furosemide", "sitagliptin",
}
_POTASSIUM_MONITORED = {
    "lisinopril", "enalapril", "ramipril", "benazepril", "losartan", "valsartan",
    "olmesartan", "spironolactone", "eplerenone", "amiloride", "triamterene",
}


def _assessment_limitation(generic: str, patient: dict | None) -> str | None:
    """Flag what could NOT be verified for a Continue disposition given missing labs.

    Keeps 'Continue' honest: the med is reasonable to continue, but we state plainly
    which routine monitoring could not be confirmed from the available record.
    """
    from backend.services.data_availability import has_renal_function

    labs = (patient or {}).get("labs") or {}
    notes: list[str] = []
    if generic in _RENAL_MONITORED and not has_renal_function(patient):
        notes.append(
            "Unable to verify renal monitoring — no recent creatinine/eGFR available"
        )
    if generic in _POTASSIUM_MONITORED and labs.get("potassium") is None:
        notes.append(
            "Unable to verify potassium monitoring — no recent serum potassium available"
        )
    return "; ".join(notes) or None


# Definitive dose-change actions that must not be issued off a contradicted lab.
_DEFINITIVE_ACTIONS = {"stop", "reduce", "adjust", "temporarily hold", "hold"}


def _conflict_guard(
    action: dict | None,
    *,
    lab_keys: tuple[str, ...],
    lab_label: str,
    patient: dict | None,
) -> dict | None:
    """Downgrade a definitive lab-driven dose change to an urgent review when the
    driving lab has clinically contradictory readings in the record.

    Policy: conservative values still drive risk *detection* (safety findings and
    scores are unchanged), but OpenRx does not issue a definitive Stop/Reduce/Hold
    off a value that the record itself disputes — the concern is surfaced
    prominently and verification is required first.
    """
    if not action or (action.get("action") or "").lower() not in _DEFINITIVE_ACTIONS:
        return action

    from backend.services.data_availability import conflicted_critical_labs

    conflicts = conflicted_critical_labs(patient)
    values = next((conflicts[key] for key in lab_keys if key in conflicts), None)
    if not values:
        return action

    labs = (patient or {}).get("labs") or {}
    trigger = next((labs.get(key) for key in lab_keys if labs.get(key) is not None), None)
    trigger_text = f"{float(trigger):g}" if trigger is not None else f"{values[0]:g}"
    values_text = " and ".join(f"{v:g}" for v in values)
    return {
        "action": "Review",
        "target_dose": None,
        "reason": (
            f"Urgent review — conflicting {lab_label} values documented ({values_text}). "
            f"{lab_label} {trigger_text} triggered this concern: {action.get('reason')}. "
            f"Verify current {lab_label} before changing therapy"
        ),
        "confidence": "Low",
        "data_limited": True,
        "data_conflicted": True,
        "urgency": "Immediate",
    }


def _continue_reason(generic: str, conditions: str) -> str:
    reasons = {
        "warfarin": "Stroke prevention for atrial fibrillation",
        "metformin": "First-line therapy for type 2 diabetes",
        "lisinopril": "Blood pressure and cardiorenal protection",
        "amlodipine": "Blood pressure control",
        "atorvastatin": "High-intensity statin indicated for hyperlipidemia",
        "allopurinol": "Urate lowering for gout prophylaxis",
        "tiotropium": "Maintenance bronchodilator for COPD",
        "spironolactone": "Aldosterone antagonist for cardiorenal benefit",
        "omeprazole": "Gastroprotection / acid suppression as indicated",
    }
    if generic in reasons:
        return reasons[generic]
    if "atrial fibrillation" in conditions and generic == "warfarin":
        return "Anticoagulation for atrial fibrillation"
    return "Continue if clinically indicated and tolerated"


def _review_reason(
    generic: str,
    *,
    active_generics: set[str],
    interaction_report: dict | None,
    patient: dict | None = None,
) -> str | None:
    """Return rationale only when action must remain Review (equivocal)."""
    if generic == "aspirin" and "warfarin" in active_generics:
        return "Increased bleeding risk with warfarin — confirm indication before continuing"
    if generic == "metformin" and any(
        "egfr" in (item.get("reason") or "").lower()
        or (item.get("severity") == "high" and generic in (item.get("medication") or "").lower())
        for item in (interaction_report or {}).get("interactions") or []
    ):
        return "Review dose with declining kidney function"
    return None


def _spironolactone_regimen_action(
    patient: dict | None,
    *,
    active_generics: set[str],
) -> dict | None:
    labs = (patient or {}).get("labs") or {}
    potassium = labs.get("potassium")
    if potassium is not None and float(potassium) >= 5.0:
        return {
            "action": "Temporarily Hold",
            "target_dose": None,
            "reason": (
                f"Serum potassium {float(potassium):g} — hold spironolactone until "
                "hyperkalemia is addressed, then reassess dose depending on indication"
            ),
        }
    if potassium is None and "lisinopril" in active_generics:
        return {
            "action": "Review",
            "target_dose": None,
            "reason": (
                "Unable to determine potassium status — serum potassium not documented. "
                "Obtain serum potassium before changing spironolactone dose"
            ),
            "confidence": "Low",
            "data_limited": True,
        }
    if potassium is not None and "lisinopril" in active_generics:
        return {
            "action": "Reduce",
            "target_dose": "Lower dose with close monitoring",
            "reason": (
                "ACE inhibitor combination — monitor potassium and renal function; "
                "reduce dose if hyperkalemia develops"
            ),
        }
    return None


def _aspirin_regimen_action(active_generics: set[str]) -> dict | None:
    if "warfarin" not in active_generics:
        return None
    return {
        "action": "Confirm indication",
        "target_dose": None,
        "reason": "Increased bleeding risk with warfarin — confirm aspirin remains indicated",
    }


def _metformin_regimen_action(patient: dict | None, med: dict | None = None) -> dict | None:
    from backend.services.data_availability import has_renal_function

    labs = (patient or {}).get("labs") or {}
    egfr = labs.get("egfr")
    if egfr is None:
        if not has_renal_function(patient):
            return {
                "action": "Review",
                "target_dose": None,
                "reason": (
                    "Unable to verify renal dosing — no recent eGFR or creatinine documented. "
                    "Obtain renal function before confirming metformin dose"
                ),
                "confidence": "Low",
                "data_limited": True,
            }
        return None
    egfr_value = float(egfr)
    if egfr_value < 30:
        return {
            "action": "Stop",
            "target_dose": None,
            "reason": (
                f"Contraindicated when eGFR is below 30 (current eGFR {egfr:g}); "
                "avoid unless benefits clearly outweigh risks"
            ),
        }
    if egfr_value < 45:
        return {
            "action": "Reduce",
            "target_dose": "500 mg BID",
            "reason": f"FDA maximum 1000 mg/day at eGFR 30–45 (current eGFR {egfr:g})",
        }
    return None


def _allopurinol_regimen_action(patient: dict | None) -> dict | None:
    egfr = _egfr_from_patient(patient)
    if egfr is not None and egfr < 60:
        return {
            "action": "Reduce",
            "target_dose": "100–200 mg daily (CKD-adjusted)",
            "reason": f"Start low and titrate slowly in CKD (eGFR {egfr:g})",
        }
    return None


def _zolpidem_regimen_action(patient: dict | None, med: dict | None = None) -> dict | None:
    conditions = " ".join(str(c).lower() for c in (patient or {}).get("conditions") or [])
    if "cirrhosis" in conditions or "child-pugh" in conditions or "hepatic" in conditions:
        current = _current_dose_text(med) if med else "10 mg nightly"
        return {
            "action": "Reduce",
            "target_dose": "5 mg at bedtime",
            "reason": "Reduce dose in hepatic impairment per FDA labeling",
        }
    return None


def _egfr_from_patient(patient: dict | None) -> float | None:
    labs = (patient or {}).get("labs") or {}
    value = labs.get("egfr")
    return float(value) if value is not None else None


def _row_from_action(med: dict, action: dict, *, patient: dict | None) -> dict:
    row = _executable_row(
        med,
        action["action"],
        action["reason"],
        target_dose=action.get("target_dose"),
        patient=patient,
        data_limited=bool(action.get("data_limited")),
    )
    if action.get("data_conflicted"):
        row["data_conflicted"] = True
        row["urgency_override"] = action.get("urgency") or "Immediate"
        row["evidence_note"] = (
            "Recommendation limited because lab values in the record conflict — "
            "verify the current value before acting."
        )
    return row


def build_recommended_regimen(
    medications: list[dict] | None,
    *,
    duplicate_therapy_report: dict | None = None,
    deprescribing_report: dict | None = None,
    guideline_report: dict | None = None,
    optimization_report: dict | None = None,
    score_simulations: list[dict] | None = None,
    cost_optimization_report: dict | None = None,
    optimization_projection: dict | None = None,
    interaction_report: dict | None = None,
    patient: dict | None = None,
) -> dict:
    active = [med for med in (medications or []) if med.get("status") in (None, "found")]
    current_regimen = [_med_display(med) for med in active]
    active_generics = {_generic(med) for med in active if _generic(med)}

    remove_generics: set[str] = set()
    swaps: list[dict] = []
    changes: list[dict] = []
    action_by_generic: dict[str, dict] = {}

    if any(_generic(med) == "ibuprofen" for med in active):
        remove_generics.add("ibuprofen")
        entry = {
            "action": "replace",
            "medication": "Ibuprofen",
            "replacement": "Acetaminophen (if analgesia needed)",
            "rationale": "Bleeding risk with anticoagulation",
        }
        changes.append(entry)
        action_by_generic["ibuprofen"] = _attach_plan_metadata({
            "medication": "Ibuprofen",
            "action": "Replace",
            "reason": entry["rationale"],
        }, patient=patient)

    statin_dup = next(
        (
            dup for dup in (duplicate_therapy_report or {}).get("duplicates") or []
            if "statin" in (dup.get("shared_therapeutic_classes") or [])
        ),
        None,
    )
    if statin_dup:
        remove_generics.add("simvastatin")
        keep = statin_dup.get("drug1") or "atorvastatin"
        if "simvastatin" in (keep or "").lower():
            keep = statin_dup.get("drug2") or "atorvastatin"
        keep_token = keep.lower().split()[0]
        entry = {
            "action": "stop",
            "medication": "Simvastatin",
            "replacement": f"Continue {_title_case(keep_token)} alone",
            "rationale": "Duplicate statin therapy",
        }
        changes.append(entry)
        action_by_generic["simvastatin"] = _attach_plan_metadata({
            "medication": "Simvastatin",
            "action": "Stop",
            "reason": "STOP — duplicate statin therapy; continue atorvastatin alone",
        }, patient=patient)
        if keep_token not in action_by_generic:
            action_by_generic[keep_token] = _attach_plan_metadata({
                "medication": _title_case(keep_token),
                "action": "Continue",
                "reason": "High-intensity statin indicated",
            }, patient=patient)

    for finding in (deprescribing_report or {}).get("findings") or []:
        for med_name in finding.get("matched_medications") or []:
            token = med_name.lower().split()[0]
            if token == "zolpidem":
                remove_generics.add(token)
                entry = {
                    "action": "deprescribe",
                    "medication": med_name,
                    "replacement": "Sleep hygiene / non-drug measures",
                    "rationale": "Beers criteria — fall and cognitive risk in older adults",
                }
                changes.append(entry)
                action_by_generic[token] = _attach_plan_metadata({
                    "medication": _title_case(token),
                    "action": "Deprescribe",
                    "reason": entry["rationale"],
                }, patient=patient)

    sglt2_gap = any(
        "sglt2" in (item.get("recommendation") or item.get("reason") or "").lower()
        for item in (guideline_report or {}).get("findings") or []
    )
    if sglt2_gap and any(_generic(med) == "glipizide" for med in active):
        remove_generics.add("glipizide")
        swaps.append({
            "from": "glipizide",
            "to": "empagliflozin",
            "rationale": "ADA/KDIGO recommendation for diabetic kidney disease",
        })
        entry = {
            "action": "switch",
            "medication": "Glipizide",
            "replacement": "Empagliflozin",
            "rationale": "Guideline-preferred agent for diabetic kidney disease",
        }
        changes.append(entry)
        action_by_generic["glipizide"] = _attach_plan_metadata({
            "medication": "Glipizide",
            "action": "Replace",
            "reason": "Switch to SGLT2 inhibitor for cardiorenal benefit",
        }, patient=patient)
        action_by_generic["empagliflozin"] = _attach_plan_metadata({
            "medication": "Empagliflozin",
            "action": "Add",
            "reason": entry["rationale"],
        }, patient=patient)

    conditions = _conditions_blob(optimization_report)
    if patient:
        patient_conditions = " ".join(
            str(item).lower() for item in (patient.get("conditions") or [])
        )
        conditions = f"{conditions} {patient_conditions}".strip()

    regimen_plan: list[dict] = []
    for med in active:
        generic = _generic(med)
        if generic in action_by_generic:
            regimen_plan.append(dict(action_by_generic[generic]))
            continue
        if generic == "metformin":
            renal_action = _conflict_guard(
                _metformin_regimen_action(patient, med),
                lab_keys=("egfr", "creatinine"),
                lab_label="eGFR",
                patient=patient,
            )
            if renal_action:
                regimen_plan.append(_row_from_action(med, renal_action, patient=patient))
                continue
        if generic == "allopurinol":
            renal_action = _conflict_guard(
                _allopurinol_regimen_action(patient),
                lab_keys=("egfr", "creatinine"),
                lab_label="eGFR",
                patient=patient,
            )
            if renal_action:
                regimen_plan.append(_row_from_action(med, renal_action, patient=patient))
                continue
        if generic == "zolpidem" and generic not in action_by_generic:
            hepatic_action = _zolpidem_regimen_action(patient, med)
            if hepatic_action and generic not in remove_generics:
                regimen_plan.append(_executable_row(
                    med,
                    hepatic_action["action"],
                    hepatic_action["reason"],
                    target_dose=hepatic_action.get("target_dose"),
                    patient=patient,
                ))
                continue
        if generic == "spironolactone":
            spiro_action = _conflict_guard(
                _spironolactone_regimen_action(
                    patient,
                    active_generics=active_generics,
                ),
                lab_keys=("potassium",),
                lab_label="potassium",
                patient=patient,
            )
            if spiro_action:
                regimen_plan.append(_row_from_action(med, spiro_action, patient=patient))
                continue
        if generic == "aspirin":
            aspirin_action = _aspirin_regimen_action(active_generics)
            if aspirin_action:
                regimen_plan.append(_executable_row(
                    med,
                    aspirin_action["action"],
                    aspirin_action["reason"],
                    target_dose=aspirin_action.get("target_dose"),
                    patient=patient,
                ))
                continue
        review = _review_reason(
            generic,
            active_generics=active_generics,
            interaction_report=interaction_report,
            patient=patient,
        )
        if review:
            regimen_plan.append(_executable_row(med, "Review", review, patient=patient))
            continue
        continue_row = _attach_plan_metadata({
            "medication": _med_display(med),
            "action": "Continue",
            "reason": _continue_reason(generic, conditions),
        }, patient=patient)
        limitation = _assessment_limitation(generic, patient)
        if limitation:
            continue_row["assessment_limitation"] = limitation
        regimen_plan.append(continue_row)

    suggested_generics = {
        _generic(med) for med in active if _generic(med) not in remove_generics
    }
    for swap in swaps:
        if swap["to"] not in suggested_generics and swap["to"] in action_by_generic:
            regimen_plan.append(dict(action_by_generic[swap["to"]]))

    suggested: list[str] = []
    for row in regimen_plan:
        med_name = row.get("medication") or ""
        if row.get("action") in {"Stop", "Replace", "Deprescribe"}:
            continue
        if med_name and med_name not in suggested:
            suggested.append(med_name)

    optimization = optimization_report or {}
    projection = optimization_projection or {}
    current_metrics = projection.get("current") or {}
    projected_metrics = projection.get("projected") or {}
    safety = optimization.get("safety_details") or {}
    best_sim = (score_simulations or [])[-1] if score_simulations else {}
    cost = cost_optimization_report or {}

    return {
        "title": "Suggested Optimized Regimen",
        "current_regimen": current_regimen,
        "suggested_regimen": suggested,
        "regimen_plan": regimen_plan,
        "global_reasoning_graph": build_global_reasoning_graph(regimen_plan, patient=patient),
        "changes": changes,
        "swaps": swaps,
        "remove_generics": sorted(remove_generics),
        "metrics": {
            "safety_score": {
                "current": optimization.get("overall_score"),
                "projected": projected_metrics.get("overall_score") or best_sim.get("projected_score"),
            },
            "component_scores": {
                "current": (current_metrics.get("component_scores") or optimization.get("component_scores")),
                "projected": projected_metrics.get("component_scores") or best_sim.get("component_scores"),
            },
            "interactions": {
                "current": current_metrics.get("interaction_count") or safety.get("interaction_count"),
                "projected": projected_metrics.get("interaction_count"),
            },
            "contraindications": {
                "current": current_metrics.get("contraindication_count") or safety.get("contraindication_count"),
                "projected": projected_metrics.get("contraindication_count"),
            },
            "renal_dose_issues": {
                "current": current_metrics.get("renal_dose_issues") or safety.get("renal_dosing_issues"),
                "projected": projected_metrics.get("renal_dose_issues"),
            },
            "hepatic_dose_issues": {
                "current": current_metrics.get("hepatic_dose_issues"),
                "projected": projected_metrics.get("hepatic_dose_issues"),
            },
            "duplicate_therapy": {
                "current": current_metrics.get("duplicate_therapy_count"),
                "projected": projected_metrics.get("duplicate_therapy_count"),
            },
            "tablets_per_day": {
                "current": current_metrics.get("tablets_per_day")
                or (optimization.get("pill_burden_details") or {}).get("tablets_per_day"),
                "projected": projected_metrics.get("tablets_per_day"),
            },
            "monthly_cost": {
                "current": cost.get("estimated_monthly_regimen_cost") or best_sim.get("current_monthly_cost"),
                "projected": projected_metrics.get("monthly_cost")
                or cost.get("projected_monthly_regimen_cost")
                or best_sim.get("projected_monthly_cost"),
            },
        },
    }


def format_recommended_regimen_text(report: dict) -> list[str]:
    regimen_plan = report.get("regimen_plan") or []
    if not regimen_plan and not report.get("suggested_regimen"):
        return []

    title = report.get("title", "Suggested Optimized Regimen")
    lines = [
        title,
        "=" * len(title),
        "",
    ]

    if regimen_plan:
        col_med, col_action, col_dose, col_reason, col_evidence, col_confidence = (
            "Medication",
            "Action",
            "Dose change",
            "Reason",
            "Evidence",
            "Confidence",
        )
        width_med = max(len(col_med), max(len(row.get("medication") or "") for row in regimen_plan))
        width_action = max(len(col_action), max(len(row.get("action") or "") for row in regimen_plan))
        width_dose = max(
            len(col_dose),
            max(len(row.get("dose_change") or row.get("target_dose") or "") for row in regimen_plan),
        )
        width_evidence = max(len(col_evidence), max(len(row.get("evidence") or "") for row in regimen_plan))
        width_confidence = max(len(col_confidence), max(len(row.get("confidence") or "") for row in regimen_plan))
        lines.append(
            f"{col_med:<{width_med}}  {col_action:<{width_action}}  {col_dose:<{width_dose}}  "
            f"{col_reason}  {col_evidence:<{width_evidence}}  {col_confidence:<{width_confidence}}"
        )
        lines.append(
            f"{'-' * width_med}  {'-' * width_action}  {'-' * width_dose}  {'-' * len(col_reason)}  "
            f"{'-' * width_evidence}  {'-' * width_confidence}"
        )
        for row in regimen_plan:
            dose_col = row.get("dose_change") or row.get("target_dose") or ""
            lines.append(
                f"{(row.get('medication') or ''):<{width_med}}  "
                f"{(row.get('action') or ''):<{width_action}}  "
                f"{dose_col:<{width_dose}}  "
                f"{row.get('reason') or ''}  "
                f"{(row.get('evidence') or ''):<{width_evidence}}  "
                f"{(row.get('confidence') or ''):<{width_confidence}}"
            )
        lines.append("")

        chain_rows = [
            row for row in regimen_plan
            if (row.get("reasoning_chain") or {}).get("graph")
            and (row.get("action") or "").lower() not in {"continue", "review"}
        ]
        if chain_rows:
            lines.append("Clinical reasoning chains")
            lines.append("-" * 24)
            for row in chain_rows:
                med = row.get("medication") or "Medication"
                graph = (row.get("reasoning_chain") or {}).get("graph") or ""
                lines.append(f"{med}:")
                for chain_line in graph.splitlines():
                    lines.append(f"  {chain_line}")
                lines.append("")

        global_graph = report.get("global_reasoning_graph")
        lines.extend(format_global_reasoning_graph_text(global_graph))
    else:
        lines.extend(["Current", "-" * 7])
        for med in report.get("current_regimen") or []:
            lines.append(f"  • {med}")
        lines.extend(["", "Suggested", "-" * 9])
        for med in report.get("suggested_regimen") or []:
            lines.append(f"  • {med}")
        lines.append("")

    metrics = report.get("metrics") or {}
    cost = metrics.get("monthly_cost") or {}
    if cost.get("current") is not None and cost.get("projected") is not None:
        lines.append(f"Estimated monthly cost: ${cost['current']:g} → ${cost['projected']:g}")
    lines.append("")
    return lines
