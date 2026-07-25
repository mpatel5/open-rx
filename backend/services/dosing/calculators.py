"""
OpenRx Module: Risk Calculators

HARDCODED
----------
• Coefficients and components in backend/engine_defaults.py (CALCULATORS)
• Condition keyword gates for Wells / MELD / Child-Pugh / NIHSS scaffolds

DYNAMIC
-------
• Patient labs, demographics, conditions, and medication list at runtime
• Clinical math (eGFR, CrCl, BSA, Child-Pugh, MELD) via
  ``backend.services.calculations`` engine

NOT ENABLED
-----------
• Wells / NIHSS scoring (scaffolds only — missing structured exam inputs)
"""

from __future__ import annotations

import math

from backend.clinical_config import diabetes_condition_keywords, get_calculator
from backend.engine_defaults import rxclass_keyword_group
from backend.services.calculations import citations_for, compute, try_compute
from backend.services.calculations.formulas.hepatic import child_pugh_class_from_score
from backend.services.clinical.allergy_detection import _normalize
from backend.services.normalization.matcher import class_keyword_match, regimen_classes


def _conditions_text(patient: dict) -> str:
    return " ".join(_normalize(c) for c in patient.get("conditions") or [])


def _has_condition(keywords: list[str], patient: dict) -> bool:
    blob = _conditions_text(patient)
    return any(keyword in blob for keyword in keywords)


def _infer_diabetes(patient: dict) -> bool:
    if patient.get("vitals", {}).get("diabetes"):
        return True
    return _has_condition(diabetes_condition_keywords(), patient)


def _infer_bp_treatment(medications: list[dict]) -> bool:
    if not medications:
        return False

    keywords = rxclass_keyword_group("ascvd_antihypertensive")
    for med in medications:
        if med.get("status") != "found":
            continue
        classes = med.get("related_concepts") or med.get("drug_classes") or []
        if any(any(k in (cls or "").lower() for k in keywords) for cls in classes):
            return True
    return False


def enrich_patient_renal_labs(patient: dict) -> dict:
    """
    Add calculated eGFR (CKD-EPI) and CrCl (Cockcroft-Gault) to patient.labs
    when serum creatinine and demographics are available.
    """
    labs = patient.get("labs") or {}
    if labs.get("egfr_calculated") is not None and labs.get("crcl_calculated") is not None:
        return patient

    patient = dict(patient)
    labs = dict(labs)

    egfr_calc = calculate_ckd_epi_egfr(patient)
    if egfr_calc and egfr_calc.get("egfr_ml_min_1_73m2") is not None:
        labs.setdefault("egfr_source", "documented" if labs.get("egfr") else "ckd_epi_2021")
        if labs.get("egfr") is None:
            labs["egfr"] = egfr_calc["egfr_ml_min_1_73m2"]
        labs["egfr_calculated"] = egfr_calc

    crcl_calc = calculate_cockcroft_gault_crcl(patient)
    if crcl_calc and crcl_calc.get("crcl_ml_min") is not None:
        labs["crcl"] = crcl_calc["crcl_ml_min"]
        labs["crcl_calculated"] = crcl_calc

    patient["labs"] = labs
    return patient


def calculate_bsa_mosteller(patient: dict) -> dict | None:
    """Body surface area (Mosteller formula) when height and weight are available."""
    vitals = patient.get("vitals") or {}
    weight_kg = vitals.get("weight_kg")
    height_cm = vitals.get("height_cm")
    result = try_compute(
        "bsa_mosteller",
        {"height_cm": height_cm, "weight_kg": weight_kg},
    )
    if not result.get("ok"):
        missing = (result.get("error") or {}).get("missing") or []
        labels = []
        for key in missing:
            if key == "weight_kg":
                labels.append("weight")
            elif key == "height_cm":
                labels.append("height")
            else:
                labels.append(key)
        if weight_kg is None and "weight" not in labels:
            labels.append("weight")
        if height_cm is None and "height" not in labels:
            labels.append("height")
        return {
            "calculator": "Body surface area (Mosteller)",
            "bsa_m2": None,
            "missing_inputs": labels or ["height", "weight"],
            "reference_url": (result.get("citations") or [{}])[0].get("url"),
            "note": result.get("notes") or "Cannot calculate BSA.",
            "formula_id": "bsa_mosteller",
            "citations": result.get("citations"),
        }

    return {
        "calculator": result["name"],
        "bsa_m2": result["value"],
        "inputs": result["inputs_used"],
        "formula": "sqrt((height_cm × weight_kg) / 3600)",
        "reference_url": (result.get("citations") or [{}])[0].get("url"),
        "source": "Mosteller RD. N Engl J Med. 1987",
        "formula_id": result["formula_id"],
        "citations": result.get("citations"),
    }


def enrich_patient_bsa(patient: dict) -> dict:
    """Attach calculated BSA to patient.vitals when height and weight are present."""
    vitals = patient.get("vitals") or {}
    if vitals.get("bsa_m2") is not None:
        return patient
    bsa = calculate_bsa_mosteller(patient)
    if not bsa or bsa.get("bsa_m2") is None:
        return patient
    patient = dict(patient)
    vitals = dict(vitals)
    vitals["bsa_m2"] = bsa["bsa_m2"]
    vitals["bsa_calculated"] = bsa
    patient["vitals"] = vitals
    return patient


def _child_pugh_points(bilirubin: float, albumin: float, inr: float, ascites_grade: str, encephalopathy_grade: str) -> tuple[int, dict]:
    result = compute(
        "child_pugh",
        {
            "bilirubin_mg_dl": bilirubin,
            "albumin_g_dl": albumin,
            "inr": inr,
            "ascites_grade": ascites_grade,
            "encephalopathy_grade": encephalopathy_grade,
        },
    )
    components = dict((result.get("extras") or {}).get("components") or {})
    return int(result["value"]), components


# child_pugh_class_from_score is imported from the calculation engine above.


def child_pugh_severity_from_class(child_pugh_class: str | None) -> str | None:
    mapping = {"A": "mild", "B": "moderate", "C": "severe"}
    if not child_pugh_class:
        return None
    return mapping.get(child_pugh_class.upper())


def resolve_hepatic_severity(patient: dict) -> tuple[str | None, dict]:
    """
    Prefer Child-Pugh class when score can be calculated; otherwise fall back to
    bilirubin/albumin/INR heuristic from label_engine.
    """
    cp = calculate_child_pugh(patient)
    if cp and cp.get("class"):
        details = {
            "child_pugh_score": cp.get("score"),
            "child_pugh_class": cp.get("class"),
            **(cp.get("components") or {}),
        }
        return child_pugh_severity_from_class(cp["class"]), details

    from backend.services.dosing.label_engine import _estimate_hepatic_severity

    return _estimate_hepatic_severity(patient)


def calculate_ckd_epi_egfr(patient: dict) -> dict | None:
    cfg = get_calculator("ckd_epi_2021") or {}
    labs = patient.get("labs") or {}
    result = try_compute(
        "ckd_epi_2021_egfr",
        {
            "creatinine_mg_dl": labs.get("creatinine"),
            "age": patient.get("age"),
            "sex": patient.get("sex"),
        },
    )
    if not result.get("ok"):
        missing = (result.get("error") or {}).get("missing") or []
        label_map = {
            "creatinine_mg_dl": "serum creatinine",
            "age": "age",
            "sex": "sex",
        }
        missing_labels = [label_map.get(m, m) for m in missing]
        if labs.get("creatinine") is None and "serum creatinine" not in missing_labels:
            missing_labels.append("serum creatinine")
        if patient.get("age") is None and "age" not in missing_labels:
            missing_labels.append("age")
        if not (patient.get("sex") or "").strip() and "sex" not in missing_labels:
            missing_labels.append("sex")
        return {
            "calculator": cfg.get("title", "CKD-EPI eGFR (2021)"),
            "egfr_ml_min_1_73m2": None,
            "missing_inputs": missing_labels,
            "reference_url": cfg.get("reference_url") or (result.get("citations") or [{}])[0].get("url"),
            "note": f"Cannot calculate eGFR without: {', '.join(missing_labels)}.",
            "formula_id": "ckd_epi_2021_egfr",
            "citations": result.get("citations"),
        }

    return {
        "calculator": cfg.get("title", result["name"]),
        "egfr_ml_min_1_73m2": result["value"],
        "ckd_stage": (result.get("extras") or {}).get("ckd_stage"),
        "inputs": result["inputs_used"],
        "reference_url": cfg.get("reference_url") or (result.get("citations") or [{}])[0].get("url"),
        "source": cfg.get("source"),
        "formula_id": result["formula_id"],
        "citations": result.get("citations"),
    }


def calculate_cockcroft_gault_crcl(patient: dict) -> dict | None:
    cfg = get_calculator("cockcroft_gault") or {}
    labs = patient.get("labs") or {}
    vitals = patient.get("vitals") or {}
    scr = labs.get("creatinine")
    age = patient.get("age")
    weight_kg = vitals.get("weight_kg")
    sex_raw = (patient.get("sex") or "").lower()

    if scr is None or age is None or weight_kg is None:
        missing = []
        if scr is None:
            missing.append("serum creatinine")
        if age is None:
            missing.append("age")
        if weight_kg is None:
            missing.append("weight")
        citations = citations_for("cockcroft_gault_crcl")
        return {
            "calculator": cfg.get("title", "Cockcroft-Gault CrCl"),
            "crcl_ml_min": None,
            "missing_inputs": missing,
            "reference_url": cfg.get("reference_url"),
            "note": f"Cannot calculate CrCl without: {', '.join(missing)}.",
            "formula_id": "cockcroft_gault_crcl",
            "citations": citations,
        }

    # Historical dosing behavior: missing sex uses male factor (document as unknown).
    result = compute(
        "cockcroft_gault_crcl",
        {
            "creatinine_mg_dl": scr,
            "age": age,
            "weight_kg": weight_kg,
            "sex": sex_raw or "male",
        },
    )
    crcl = result["value"]
    threshold = cfg.get("crcl_review_threshold")
    return {
        "calculator": cfg.get("title", result["name"]),
        "crcl_ml_min": crcl,
        "inputs": {
            "creatinine_mg_dl": scr,
            "age": age,
            "weight_kg": weight_kg,
            "sex": sex_raw or "unknown",
        },
        "reference_url": cfg.get("reference_url") or (result.get("citations") or [{}])[0].get("url"),
        "source": cfg.get("source"),
        "formula_id": result["formula_id"],
        "citations": result.get("citations"),
        "recommendation": (
            f"CrCl <{threshold}: review renally cleared drugs; cross-check eGFR for comprehensive renal review."
            if threshold is not None and crcl < threshold
            else "Use with CKD-EPI eGFR for comprehensive renal medication review."
        ),
    }


def _ascvd_term_value(name: str, ln_age, ln_tc, ln_hdl, ln_sbp, treated_i, untreated_i, smoker_i, diabetes_i):
    values = {
        "ln_age": ln_age,
        "ln_age_sq": ln_age ** 2,
        "ln_tc": ln_tc,
        "ln_age_x_ln_tc": ln_age * ln_tc,
        "ln_hdl": ln_hdl,
        "ln_age_x_ln_hdl": ln_age * ln_hdl,
        "treated_sbp": treated_i * ln_sbp,
        "ln_age_x_treated_sbp": ln_age * treated_i * ln_sbp,
        "untreated_sbp": untreated_i * ln_sbp,
        "ln_age_x_untreated_sbp": ln_age * untreated_i * ln_sbp,
        "smoker": smoker_i,
        "ln_age_x_smoker": ln_age * smoker_i,
        "diabetes": diabetes_i,
    }
    return values.get(name, 0)


def _ascvd_pooled_cohort(
    age: int,
    sex: str,
    total_cholesterol: float,
    hdl: float,
    sbp: float,
    bp_treated: bool,
    smoker: bool,
    diabetes: bool,
    race_black: bool = False,
) -> float | None:
    cfg = get_calculator("ascvd_2013")
    if age < cfg.get("age_min", 40) or age > cfg.get("age_max", 79):
        return None

    ln_age = math.log(age)
    ln_tc = math.log(total_cholesterol)
    ln_hdl = math.log(hdl)
    ln_sbp = math.log(sbp)
    smoker_i = 1 if smoker else 0
    diabetes_i = 1 if diabetes else 0
    treated_i = 1 if bp_treated else 0
    untreated_i = 0 if bp_treated else 1

    if sex == "female":
        cohort_key = "female_black" if race_black else "female_white"
    else:
        cohort_key = "male_black" if race_black else "male_white"
    cohort = cfg.get(cohort_key) or {}

    s = 0.0
    for term_name, coef in cohort.get("terms") or []:
        s += coef * _ascvd_term_value(
            term_name, ln_age, ln_tc, ln_hdl, ln_sbp, treated_i, untreated_i, smoker_i, diabetes_i,
        )

    baseline = cohort.get("baseline")
    mean = cohort.get("mean")
    if baseline is None or mean is None:
        return None

    risk = 1 - baseline ** (math.exp(s - mean))
    return round(max(0.0, min(risk, 1.0)) * 100, 1)


def calculate_ascvd_risk(patient: dict, medications: list[dict]) -> dict | None:
    cfg = get_calculator("ascvd_2013")
    age = patient.get("age")
    sex = (patient.get("sex") or "").lower()
    vitals = patient.get("vitals") or {}

    total_cholesterol = vitals.get("total_cholesterol_mg_dl")
    hdl = vitals.get("hdl_mg_dl")
    sbp = vitals.get("systolic_bp_mmhg")

    if age is None or not sex:
        missing = []
        if age is None:
            missing.append("age")
        if not sex:
            missing.append("sex")
        return {
            "calculator": cfg.get("title", "ASCVD 10-year risk"),
            "ten_year_risk_percent": None,
            "missing_inputs": missing,
            "reference_url": cfg.get("reference_url"),
            "note": f"Cannot calculate ASCVD risk without: {', '.join(missing)}.",
        }

    missing = []
    if total_cholesterol is None:
        missing.append("total cholesterol")
    if hdl is None:
        missing.append("HDL")
    if sbp is None:
        missing.append("systolic BP")

    if missing:
        return {
            "calculator": cfg.get("title", "ASCVD 10-year risk"),
            "ten_year_risk_percent": None,
            "missing_inputs": missing,
            "reference_url": cfg.get("reference_url"),
            "note": f"Cannot calculate ASCVD risk without: {', '.join(missing)}.",
        }

    smoker = bool(patient.get("smoking"))
    diabetes = _infer_diabetes(patient)
    bp_treated = vitals.get("bp_treated")
    if bp_treated is None:
        bp_treated = _infer_bp_treatment(medications)

    race_black = vitals.get("race_black") is True

    risk = _ascvd_pooled_cohort(
        age=age,
        sex=sex,
        total_cholesterol=total_cholesterol,
        hdl=hdl,
        sbp=sbp,
        bp_treated=bp_treated,
        smoker=smoker,
        diabetes=diabetes,
        race_black=race_black,
    )

    if risk is None:
        return {
            "calculator": cfg.get("title", "ASCVD 10-year risk"),
            "ten_year_risk_percent": None,
            "note": f"ASCVD pooled cohort applies to ages {cfg.get('age_min')}–{cfg.get('age_max')}.",
            "reference_url": cfg.get("reference_url"),
        }

    category = "lower"
    recommendation = "Emphasize lifestyle; statin based on risk discussion and preferences."
    for tier in sorted(cfg.get("risk_tiers") or [], key=lambda t: t.get("min_percent", 0), reverse=True):
        if risk >= tier.get("min_percent", 0):
            category = tier.get("category", category)
            if category == "high":
                recommendation = "Discuss moderate- to high-intensity statin per ACC/AHA primary prevention."
            elif category == "borderline":
                recommendation = "Risk-based statin and lifestyle counseling; consider coronary artery calcium if borderline."
            break

    return {
        "calculator": cfg.get("title", "ASCVD 10-year risk"),
        "ten_year_risk_percent": risk,
        "risk_category": category,
        "inputs": {
            "age": age,
            "sex": sex,
            "total_cholesterol_mg_dl": total_cholesterol,
            "hdl_mg_dl": hdl,
            "systolic_bp_mmhg": sbp,
            "bp_treated": bp_treated,
            "smoker": smoker,
            "diabetes": diabetes,
            "race_black": race_black,
        },
        "recommendation": recommendation,
        "reference_url": cfg.get("reference_url"),
        "source": cfg.get("source"),
    }


def _score_calculator_components(
    components_cfg: list[dict],
    patient: dict,
    medications: list[dict],
) -> tuple[int, dict]:
    age = patient.get("age")
    sex = (patient.get("sex") or "").lower()
    labs = patient.get("labs") or {}
    med_classes_set = regimen_classes(medications)
    score = 0
    components = {}
    scored_ids: set[str] = set()

    for comp in components_cfg:
        cid = comp["id"]
        if cid in scored_ids:
            continue
        matched = False
        if comp.get("condition_keywords") and _has_condition(comp["condition_keywords"], patient):
            matched = True
        elif comp.get("diabetes") and _infer_diabetes(patient):
            matched = True
        elif comp.get("min_age") is not None and age is not None:
            if age >= comp["min_age"] and (comp.get("max_age") is None or age <= comp["max_age"]):
                matched = True
        elif comp.get("required_sex") and sex == comp["required_sex"]:
            if comp.get("min_age") is None or (age is not None and age >= comp["min_age"]):
                matched = True
        elif comp.get("creatinine_threshold") is not None and labs.get("creatinine"):
            if labs["creatinine"] > comp["creatinine_threshold"]:
                matched = True
        elif comp.get("crcl_threshold") is not None and labs.get("crcl") is not None:
            if labs["crcl"] < comp["crcl_threshold"]:
                matched = True
        elif comp.get("rxclass_groups"):
            for group_id in comp["rxclass_groups"]:
                if class_keyword_match(med_classes_set, rxclass_keyword_group(group_id)):
                    matched = True
                    break
        elif comp.get("also_alcohol") and patient.get("smoking"):
            matched = True

        if matched:
            points = int(comp.get("points", 1))
            components[cid] = points
            score += points
            scored_ids.add(cid)

    return score, components


def calculate_cha2ds2_vasc(patient: dict) -> dict | None:
    cfg = get_calculator("cha2ds2_vasc")
    if not _has_condition(cfg.get("requires_condition_keywords") or [], patient):
        return None

    age = patient.get("age")
    if age is None:
        return {
            "calculator": cfg.get("title", "CHA2DS2-VASc"),
            "score": None,
            "risk_category": "unknown",
            "components": {},
            "missing_inputs": ["age"],
            "reference_url": cfg.get("reference_url"),
            "note": "Cannot calculate CHA2DS2-VASc without: age.",
        }

    score, components = _score_calculator_components(cfg.get("components") or [], patient, [])

    if score <= 1:
        risk = "low"
        recommendation = "Low stroke risk; anticoagulation decision still requires clinical review."
    elif score == 2:
        risk = "low_moderate"
        recommendation = "Score of 2 often warrants considering anticoagulation."
    else:
        risk = "moderate_high"
        recommendation = "Score >=3 generally favors oral anticoagulation unless bleeding risk dominates."

    return {
        "calculator": cfg.get("title", "CHA2DS2-VASc"),
        "score": score,
        "risk_category": risk,
        "components": components,
        "recommendation": recommendation,
        "reference_url": cfg.get("reference_url"),
        "source": cfg.get("source"),
    }


def calculate_has_bled(patient: dict, medications: list[dict]) -> dict | None:
    cfg = get_calculator("has_bled")
    if not _has_condition(cfg.get("requires_condition_keywords") or ["atrial fibrillation"], patient):
        return None

    score, components = _score_calculator_components(cfg.get("components") or [], patient, medications)
    low_max = cfg.get("low_risk_max_score", 2)
    risk = "low" if score <= low_max else "high"

    return {
        "calculator": cfg.get("title", "HAS-BLED"),
        "score": score,
        "risk_category": risk,
        "components": components,
        "recommendation": (
            "High HAS-BLED does not forbid anticoagulation but warrants bleeding mitigation and monitoring."
            if risk == "high"
            else "Lower bleeding risk score; still monitor clinically."
        ),
        "reference_url": cfg.get("reference_url"),
        "source": cfg.get("source"),
    }


def _scaffold_calculator(
    calculator_id: str,
    patient: dict,
    *,
    input_labels: dict[str, str] | None = None,
) -> dict | None:
    cfg = get_calculator(calculator_id)
    if not cfg:
        return None
    if not _has_condition(cfg.get("requires_condition_keywords") or [], patient):
        return None

    labs = patient.get("labs") or {}
    missing: list[str] = []
    for key in cfg.get("required_inputs") or []:
        label = (input_labels or {}).get(key) or key.replace("_", " ").title()
        if key in {"bilirubin", "albumin", "inr", "sodium", "creatinine"}:
            lab_key = {
                "bilirubin": "bilirubin",
                "albumin": "albumin",
                "inr": "inr",
                "sodium": "sodium",
                "creatinine": "creatinine",
            }.get(key, key)
            if labs.get(lab_key) is None:
                missing.append(label)
        else:
            missing.append(label)

    return {
        "calculator": cfg.get("title", calculator_id),
        "score": None,
        "missing_inputs": missing,
        "reference_url": cfg.get("reference_url"),
        "source": cfg.get("source"),
        "note": (
            f"Cannot calculate {cfg.get('title', calculator_id)} — "
            f"missing: {', '.join(missing)}."
            if missing
            else f"{cfg.get('title', calculator_id)} requires structured exam inputs."
        ),
    }


def calculate_wells_pe(patient: dict) -> dict | None:
    return _scaffold_calculator(
        "wells_pe",
        patient,
        input_labels={"clinical_probability_items": "Wells clinical criteria"},
    )


def calculate_wells_dvt(patient: dict) -> dict | None:
    return _scaffold_calculator(
        "wells_dvt",
        patient,
        input_labels={"clinical_probability_items": "Wells clinical criteria"},
    )


def calculate_meld_na(patient: dict) -> dict | None:
    cfg = get_calculator("meld_na") or {}
    if not _has_condition(cfg.get("requires_condition_keywords") or [], patient):
        return None

    labs = patient.get("labs") or {}
    result = try_compute(
        "meld",
        {
            "bilirubin_mg_dl": labs.get("bilirubin"),
            "inr": labs.get("inr"),
            "creatinine_mg_dl": labs.get("creatinine"),
            "sodium_meq_l": labs.get("sodium"),
            "dialysis": patient.get("on_dialysis") or labs.get("dialysis"),
        },
    )
    if not result.get("ok"):
        missing = (result.get("error") or {}).get("missing") or []
        label_map = {
            "bilirubin_mg_dl": "Total bilirubin",
            "inr": "INR",
            "creatinine_mg_dl": "Serum creatinine",
            "sodium_meq_l": "Serum sodium",
        }
        # Sodium is optional for MELD; only report core missing labs.
        missing_labels = [
            label_map.get(m, m)
            for m in missing
            if m in {"bilirubin_mg_dl", "inr", "creatinine_mg_dl"}
        ]
        for key, label in (
            ("bilirubin", "Total bilirubin"),
            ("inr", "INR"),
            ("creatinine", "Serum creatinine"),
        ):
            if labs.get(key) is None and label not in missing_labels:
                missing_labels.append(label)
        return {
            "calculator": cfg.get("title", "MELD-Na score"),
            "score": None,
            "missing_inputs": missing_labels,
            "reference_url": cfg.get("reference_url") or (result.get("citations") or [{}])[0].get("url"),
            "source": cfg.get("source"),
            "note": (
                f"Cannot calculate MELD — missing: {', '.join(missing_labels)}."
                if missing_labels
                else result.get("notes")
            ),
            "formula_id": "meld",
            "citations": result.get("citations"),
        }

    extras = result.get("extras") or {}
    return {
        "calculator": cfg.get("title", result["name"]),
        "score": result["value"],
        "meld": extras.get("meld"),
        "meld_na": extras.get("meld_na", result["value"]),
        "inputs": result["inputs_used"],
        "reference_url": cfg.get("reference_url") or (result.get("citations") or [{}])[0].get("url"),
        "source": cfg.get("source"),
        "formula_id": result["formula_id"],
        "citations": result.get("citations"),
        "note": result.get("notes"),
    }


def calculate_child_pugh(patient: dict) -> dict | None:
    cfg = get_calculator("child_pugh") or {}
    if not _has_condition(cfg.get("requires_condition_keywords") or [], patient):
        return None

    labs = patient.get("labs") or {}
    bilirubin = labs.get("bilirubin")
    albumin = labs.get("albumin")
    inr = labs.get("inr")
    ascites_grade = labs.get("ascites_grade") or patient.get("ascites_grade")
    encephalopathy_grade = labs.get("encephalopathy_grade") or patient.get("encephalopathy_grade")

    result = try_compute(
        "child_pugh",
        {
            "bilirubin_mg_dl": bilirubin,
            "albumin_g_dl": albumin,
            "inr": inr,
            "ascites_grade": ascites_grade,
            "encephalopathy_grade": encephalopathy_grade,
        },
    )
    if not result.get("ok"):
        missing = (result.get("error") or {}).get("missing") or []
        label_map = {
            "bilirubin_mg_dl": "bilirubin",
            "albumin_g_dl": "albumin",
            "inr": "inr",
            "ascites_grade": "ascites_grade",
            "encephalopathy_grade": "encephalopathy_grade",
        }
        missing_labels = [label_map.get(m, m) for m in missing]
        for key, label in (
            (bilirubin, "bilirubin"),
            (albumin, "albumin"),
            (inr, "inr"),
            (ascites_grade, "ascites_grade"),
            (encephalopathy_grade, "encephalopathy_grade"),
        ):
            if key is None and label not in missing_labels:
                missing_labels.append(label)
        return {
            "calculator": cfg.get("title", "Child-Pugh score"),
            "score": None,
            "class": None,
            "missing_inputs": missing_labels,
            "reference_url": cfg.get("reference_url") or (result.get("citations") or [{}])[0].get("url"),
            "source": cfg.get("source"),
            "note": f"Cannot calculate Child-Pugh without: {', '.join(missing_labels)}.",
            "formula_id": "child_pugh",
            "citations": result.get("citations"),
        }

    extras = result.get("extras") or {}
    child_class = extras.get("class")
    return {
        "calculator": cfg.get("title", result["name"]),
        "score": result["value"],
        "class": child_class,
        "components": extras.get("components"),
        "inputs": result["inputs_used"],
        "reference_url": cfg.get("reference_url") or (result.get("citations") or [{}])[0].get("url"),
        "source": cfg.get("source"),
        "formula_id": result["formula_id"],
        "citations": result.get("citations"),
    }


def calculate_nih_stroke_scale(patient: dict) -> dict | None:
    return _scaffold_calculator(
        "nih_stroke_scale",
        patient,
        input_labels={"neurologic_exam_items": "NIHSS neurologic exam items"},
    )


def run_risk_calculators(
    patient: dict,
    medications: list[dict],
    *,
    ascvd_result: dict | None = None,
) -> dict:
    if (patient.get("labs") or {}).get("egfr_calculated") is None:
        patient = enrich_patient_renal_labs(patient)

    ascvd = ascvd_result if ascvd_result is not None else calculate_ascvd_risk(patient, medications)

    return {
        "ckd_epi_egfr": calculate_ckd_epi_egfr(patient),
        "bsa_mosteller": calculate_bsa_mosteller(patient),
        "ascvd_ten_year": ascvd,
        "cha2ds2_vasc": calculate_cha2ds2_vasc(patient),
        "has_bled": calculate_has_bled(patient, medications),
        "wells_pe": calculate_wells_pe(patient),
        "wells_dvt": calculate_wells_dvt(patient),
        "meld_na": calculate_meld_na(patient),
        "child_pugh": calculate_child_pugh(patient),
        "nih_stroke_scale": calculate_nih_stroke_scale(patient),
        "cockcroft_gault_crcl": calculate_cockcroft_gault_crcl(patient),
        "renal_labs_used": patient.get("labs"),
    }
