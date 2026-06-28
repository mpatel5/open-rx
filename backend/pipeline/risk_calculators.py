"""
Clinical risk calculators (MDCalc-aligned formulas, implemented locally).

CHA2DS2-VASc, HAS-BLED, ASCVD 10-year risk, CKD-EPI eGFR (2021), and
Cockcroft-Gault creatinine clearance.
"""

import math

from backend.data.rxclass_groups import rxclass_keywords
from backend.pipeline.allergy_conflicts import _normalize
from backend.pipeline.med_matching import class_keyword_match, regimen_classes

MDCALC_ASCVD_URL = "https://www.mdcalc.com/calc/9979/ascvd-2013-risk-calculator-aha-acc"
MDCALC_EGFR_URL = "https://www.mdcalc.com/calc/3939/mdrd-gfr-equation-glomerular-filtration-rate"
MDCALC_CRCL_URL = "https://www.mdcalc.com/calc/38/creatinine-clearance-cockcroft-gault-equation"


def _conditions_text(patient: dict) -> str:
    return " ".join(_normalize(c) for c in patient.get("conditions") or [])


def _has_condition(keywords: list[str], patient: dict) -> bool:
    blob = _conditions_text(patient)
    return any(keyword in blob for keyword in keywords)


def _infer_diabetes(patient: dict) -> bool:
    if patient.get("vitals", {}).get("diabetes"):
        return True
    return _has_condition(
        ["diabetes", "diabetes mellitus", "type 2 diabetes", "type 1 diabetes"],
        patient,
    )


def _infer_bp_treatment(medications: list[dict]) -> bool:
    if not medications:
        return False

    keywords = rxclass_keywords("ascvd_antihypertensive")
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
    patient = dict(patient)
    labs = dict(patient.get("labs") or {})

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


def calculate_ckd_epi_egfr(patient: dict) -> dict | None:
    """
    CKD-EPI 2021 (race-free) eGFR from serum creatinine, age, and sex.
    """
    labs = patient.get("labs") or {}
    scr = labs.get("creatinine")
    age = patient.get("age")
    sex = (patient.get("sex") or "").lower()

    if scr is None or age is None or not sex:
        missing = []
        if scr is None:
            missing.append("serum creatinine")
        if age is None:
            missing.append("age")
        if not sex:
            missing.append("sex")
        return {
            "calculator": "CKD-EPI eGFR (2021)",
            "egfr_ml_min_1_73m2": None,
            "missing_inputs": missing,
            "reference_url": MDCALC_EGFR_URL,
            "note": f"Cannot calculate eGFR without: {', '.join(missing)}.",
        }

    if sex == "female":
        kappa = 0.7
        alpha = -0.241
        sex_factor = 1.012
    else:
        kappa = 0.9
        alpha = -0.302
        sex_factor = 1.0

    ratio = scr / kappa
    egfr = (
        142
        * (min(ratio, 1) ** alpha)
        * (max(ratio, 1) ** -1.200)
        * (0.9938 ** age)
        * sex_factor
    )
    egfr = round(egfr, 1)

    stage = "G1"
    if egfr < 90:
        stage = "G2"
    if egfr < 60:
        stage = "G3"
    if egfr < 45:
        stage = "G3b"
    if egfr < 30:
        stage = "G4"
    if egfr < 15:
        stage = "G5"

    return {
        "calculator": "CKD-EPI eGFR (2021)",
        "egfr_ml_min_1_73m2": egfr,
        "ckd_stage": stage,
        "inputs": {"creatinine_mg_dl": scr, "age": age, "sex": sex},
        "reference_url": MDCALC_EGFR_URL,
        "source": "NKF CKD-EPI 2021 creatinine equation (OpenRx)",
    }


def calculate_cockcroft_gault_crcl(patient: dict) -> dict | None:
    """
    Cockcroft-Gault creatinine clearance for drug dosing (mL/min).
    """
    labs = patient.get("labs") or {}
    vitals = patient.get("vitals") or {}
    scr = labs.get("creatinine")
    age = patient.get("age")
    sex = (patient.get("sex") or "").lower()
    weight_kg = vitals.get("weight_kg")

    if scr is None or age is None or weight_kg is None:
        missing = []
        if scr is None:
            missing.append("serum creatinine")
        if age is None:
            missing.append("age")
        if weight_kg is None:
            missing.append("weight")
        return {
            "calculator": "Cockcroft-Gault CrCl",
            "crcl_ml_min": None,
            "missing_inputs": missing,
            "reference_url": MDCALC_CRCL_URL,
            "note": f"Cannot calculate CrCl without: {', '.join(missing)}.",
        }

    sex_factor = 0.85 if sex == "female" else 1.0
    crcl = ((140 - age) * weight_kg * sex_factor) / (72 * scr)
    crcl = round(crcl, 1)

    return {
        "calculator": "Cockcroft-Gault CrCl",
        "crcl_ml_min": crcl,
        "inputs": {
            "creatinine_mg_dl": scr,
            "age": age,
            "weight_kg": weight_kg,
            "sex": sex or "unknown",
        },
        "reference_url": MDCALC_CRCL_URL,
        "source": "Cockcroft-Gault (OpenRx); preferred for some drug dosing adjustments",
        "recommendation": (
            "CrCl <30: review renally cleared drugs; metformin contraindicated if eGFR also <30."
            if crcl < 30
            else "Use with CKD-EPI eGFR for comprehensive renal medication review."
        ),
    }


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
    if age < 40 or age > 79:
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
        if race_black:
            s = (
                17.114 * ln_age
                + 0.940 * ln_tc
                + -18.920 * ln_hdl
                + 4.475 * ln_age * ln_hdl
                + 29.291 * treated_i * ln_sbp
                + -6.432 * ln_age * treated_i * ln_sbp
                + 27.820 * untreated_i * ln_sbp
                + -6.087 * ln_age * untreated_i * ln_sbp
                + 0.691 * smoker_i
                + 0.874 * diabetes_i
            )
            baseline = 0.9533
            mean = 86.61
        else:
            s = (
                -29.799 * ln_age
                + 4.884 * ln_age ** 2
                + 13.540 * ln_tc
                + -3.114 * ln_age * ln_tc
                + -13.578 * ln_hdl
                + 3.149 * ln_age * ln_hdl
                + 2.019 * treated_i * ln_sbp
                + 1.957 * untreated_i * ln_sbp
                + 7.574 * smoker_i
                + -1.665 * ln_age * smoker_i
                + 0.661 * diabetes_i
            )
            baseline = 0.9665
            mean = -29.18
    else:
        if race_black:
            s = (
                2.469 * ln_age
                + 0.302 * ln_tc
                + -0.307 * ln_hdl
                + 1.916 * treated_i * ln_sbp
                + 1.809 * untreated_i * ln_sbp
                + 0.549 * smoker_i
                + 0.645 * diabetes_i
            )
            baseline = 0.8954
            mean = 19.54
        else:
            s = (
                12.344 * ln_age
                + 11.853 * ln_tc
                + -2.664 * ln_age * ln_tc
                + -7.990 * ln_hdl
                + 1.769 * ln_age * ln_hdl
                + 1.797 * treated_i * ln_sbp
                + 1.764 * untreated_i * ln_sbp
                + 7.837 * smoker_i
                + -1.795 * ln_age * smoker_i
                + 0.658 * diabetes_i
            )
            baseline = 0.9144
            mean = 61.18

    risk = 1 - baseline ** (math.exp(s - mean))
    return round(max(0.0, min(risk, 1.0)) * 100, 1)


def calculate_ascvd_risk(patient: dict, medications: list[dict]) -> dict | None:
    """
    ACC/AHA 2013 Pooled Cohort 10-year ASCVD risk (white/other default if race unknown).
    """
    age = patient.get("age")
    sex = (patient.get("sex") or "").lower()
    vitals = patient.get("vitals") or {}

    total_cholesterol = vitals.get("total_cholesterol_mg_dl")
    hdl = vitals.get("hdl_mg_dl")
    sbp = vitals.get("systolic_bp_mmhg")

    if age is None or not sex:
        return {
            "calculator": "ASCVD 10-year risk",
            "ten_year_risk_percent": None,
            "note": "Requires age and sex.",
            "reference_url": MDCALC_ASCVD_URL,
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
            "calculator": "ASCVD 10-year risk",
            "ten_year_risk_percent": None,
            "missing_inputs": missing,
            "reference_url": MDCALC_ASCVD_URL,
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
            "calculator": "ASCVD 10-year risk",
            "ten_year_risk_percent": None,
            "note": "ASCVD pooled cohort applies to ages 40–79.",
            "reference_url": MDCALC_ASCVD_URL,
        }

    if risk >= 7.5:
        category = "borderline_high_or_higher"
        recommendation = "Discuss moderate- to high-intensity statin per ACC/AHA primary prevention."
    elif risk >= 5.0:
        category = "borderline"
        recommendation = "Risk-based statin and lifestyle counseling; consider coronary artery calcium if borderline."
    else:
        category = "lower"
        recommendation = "Emphasize lifestyle; statin based on risk discussion and preferences."

    return {
        "calculator": "ASCVD 10-year risk",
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
        "reference_url": MDCALC_ASCVD_URL,
        "source": "ACC/AHA 2013 Pooled Cohort Equations (OpenRx)",
    }


def calculate_cha2ds2_vasc(patient: dict) -> dict | None:
    if not _has_condition(
        ["atrial fibrillation", "atrial fib", "afib", "a-fib"],
        patient,
    ):
        return None

    age = patient.get("age")
    if age is None:
        return {
            "calculator": "CHA2DS2-VASc",
            "score": None,
            "risk_category": "unknown",
            "components": {},
            "reference_url": "https://www.mdcalc.com/calc/801/cha2ds2-vasc-score-atrial-fibrillation-stroke-risk",
            "note": "Age not documented; CHA2DS2-VASc cannot be calculated.",
        }

    components = {}
    score = 0

    if _has_condition(
        ["heart failure", "hfref", "hfpef", "chf", "congestive heart failure", "lvef"],
        patient,
    ):
        components["chf"] = 1
        score += 1

    if _has_condition(["hypertension", "htn", "high blood pressure"], patient):
        components["hypertension"] = 1
        score += 1

    if age >= 75:
        components["age_75_plus"] = 2
        score += 2
    elif age >= 65:
        components["age_65_74"] = 1
        score += 1

    if _infer_diabetes(patient):
        components["diabetes"] = 1
        score += 1

    if _has_condition(
        ["stroke", "tia", "transient ischemic", "prior stroke", "cva"],
        patient,
    ):
        components["stroke_tia"] = 2
        score += 2

    if _has_condition(
        [
            "myocardial infarction", "coronary artery disease", "cad", "ascvd",
            "peripheral artery disease", "pad", "aortic plaque", "revascularization",
        ],
        patient,
    ):
        components["vascular_disease"] = 1
        score += 1

    sex = (patient.get("sex") or "").lower()
    if sex == "female" and age >= 65:
        components["sex_category_female"] = 1
        score += 1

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
        "calculator": "CHA2DS2-VASc",
        "score": score,
        "risk_category": risk,
        "components": components,
        "recommendation": recommendation,
        "reference_url": "https://www.mdcalc.com/calc/801/cha2ds2-vasc-score-atrial-fibrillation-stroke-risk",
        "source": "ACC/AHA Atrial Fibrillation (OpenRx)",
    }


def calculate_has_bled(patient: dict, medications: list[dict]) -> dict | None:
    if not _has_condition(
        ["atrial fibrillation", "atrial fib", "afib", "a-fib"],
        patient,
    ):
        return None

    age = patient.get("age")
    components = {}
    score = 0

    if _has_condition(["hypertension", "htn", "high blood pressure"], patient):
        components["hypertension"] = 1
        score += 1

    labs = patient.get("labs") or {}
    if labs.get("creatinine") and labs["creatinine"] > 2.26:
        components["abnormal_renal_function"] = 1
        score += 1
    elif labs.get("crcl") is not None and labs["crcl"] < 30:
        components["abnormal_renal_function"] = 1
        score += 1
    elif _has_condition(
        ["chronic kidney", "ckd", "renal failure", "dialysis", "esrd"],
        patient,
    ):
        components["abnormal_renal_function"] = 1
        score += 1

    if _has_condition(
        ["cirrhosis", "liver failure", "hepatitis", "liver disease"],
        patient,
    ):
        components["abnormal_liver_function"] = 1
        score += 1

    if _has_condition(["stroke", "prior stroke", "cva", "intracranial hemorrhage"], patient):
        components["stroke"] = 1
        score += 1

    if _has_condition(
        ["gi bleed", "gastrointestinal bleed", "bleeding", "hemorrhage"],
        patient,
    ):
        components["bleeding_history"] = 1
        score += 1

    med_classes_set = regimen_classes(medications)
    if class_keyword_match(med_classes_set, rxclass_keywords("has_bled_anticoagulant")):
        components["labile_inr_or_anticoagulant"] = 1
        score += 1

    if age is not None and age > 65:
        components["elderly"] = 1
        score += 1

    if class_keyword_match(med_classes_set, rxclass_keywords("has_bled_bleeding_meds")):
        components["bleeding_meds"] = 1
        score += 1

    if patient.get("smoking"):
        components["alcohol_or_smoking_proxy"] = 1
        score += 1

    risk = "low" if score <= 2 else "high"

    return {
        "calculator": "HAS-BLED",
        "score": score,
        "risk_category": risk,
        "components": components,
        "recommendation": (
            "High HAS-BLED does not forbid anticoagulation but warrants bleeding mitigation and monitoring."
            if risk == "high"
            else "Lower bleeding risk score; still monitor clinically."
        ),
        "reference_url": "https://www.mdcalc.com/calc/807/has-bled-score-major-bleeding-risk",
        "source": "HAS-BLED (OpenRx)",
    }


def run_risk_calculators(patient: dict, medications: list[dict]) -> dict:
    patient = enrich_patient_renal_labs(patient)

    return {
        "cha2ds2_vasc": calculate_cha2ds2_vasc(patient),
        "has_bled": calculate_has_bled(patient, medications),
        "ascvd_ten_year": calculate_ascvd_risk(patient, medications),
        "ckd_epi_egfr": calculate_ckd_epi_egfr(patient),
        "cockcroft_gault_crcl": calculate_cockcroft_gault_crcl(patient),
        "renal_labs_used": patient.get("labs"),
    }
