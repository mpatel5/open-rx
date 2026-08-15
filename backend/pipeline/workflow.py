"""
OpenRx Module: Input Processing (Workflow)

HARDCODED
----------
• MED_LINE_SKIP_KEYWORDS, DOSAGE_PATTERN, regex fallback extraction heuristics

DYNAMIC
-------
• Groq LLM extraction when GROQ_API_KEY is set
• OCR / PDF parsing; RxNorm normalization downstream
"""

from __future__ import annotations

import json
import os
import re
import shutil

import fitz  # PyMuPDF
import pytesseract
from PIL import Image, ImageOps

from backend.services.dosing.patient_labs import apply_reproductive_sex_guards
from backend.services.normalization.sig_parser import parse_medication_sig

_groq_client = None

MIN_CANDIDATE_LEN = 4
MAX_CANDIDATES = 150
SUPPORTED_IMAGE_EXTS = [".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"]
MIN_PDF_TEXT_CHARS = 20
MIN_OCR_WIDTH = 1400

_tesseract = shutil.which("tesseract")
if _tesseract:
    pytesseract.pytesseract.tesseract_cmd = _tesseract
elif os.name == "nt":
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

DOSAGE_PATTERN = re.compile(
    r"\b\d+\.?\d*\s*(mg|mcg|ml|g|units?|tablets?|caps?|capsules?|patch)\b",
    re.IGNORECASE,
)

# Numbered med lists use "1." / "1)" / "1 -". Do NOT treat "5 mg tablet" as item 5.
NUMBERED_MEDICATION_LINE = re.compile(r"^\d+[.)]\s+(.+)$")
STRENGTH_LINE = re.compile(
    r"^\d+\.?\d*\s*(mg|mcg|µg|ug|g|ml|units?)\b",
    re.IGNORECASE,
)

MEDICATION_TABLE_HEADER_LINES = frozenset({
    "medication",
    "medications",
    "strength",
    "strength / form",
    "form",
    "directions",
    "dose",
    "sig",
})

COLUMNAR_META_LINES = frozenset({
    "patient",
    "age",
    "sex",
    "female",
    "male",
    "review",
    "dob",
    "name",
    "openrx demonstration patient",
    "comprehensive medication review",
    "medication list summary",
})

MED_LINE_SKIP_KEYWORDS = [
    "patient", "name", "date", "doctor", "address", "phone",
    "dob", "age", "refill", "prescriber", "pharmacy", "npi",
    "signature", "qty", "quantity", "dispense", "directions",
    "take", "sig:", "route", "insurance", "rx#", "rx ",
    "allerg", "medical history", "condition", "notes",
    "egfr", "gfr", "scr", "creatinine", "potassium", "ml/min",
]

ALLERGY_SECTION_STOP_HEADERS = [
    "pharmacy", "insurance", "medications", "current medications", "last updated",
    "indications on file",
    "labs", "lab ", "weight", "wt", "pregnant", "breastfeeding", "vitals",
    "egfr", "scr", "creatinine",
]

ALLERGY_JUNK_TERMS = frozenset({
    "labs", "lab", "weight", "wt", "kg", "pregnant", "breastfeeding",
    "no", "yes", "none", "nkda", "nka", "unknown", "field", "value",
})

TABLE_HEADER_BLOCKLIST = frozenset({
    "allergen", "reaction", "allergy", "allergies",
    "drug", "drugs", "field", "value", "medication", "medications",
    "condition", "conditions", "medical history", "diagnoses",
    "problem list", "known allergies", "drug allergies",
    "current medications", "medication list",
})

ALLERGY_REACTION_DESCRIPTOR_TERMS = frozenset({
    "rash", "hives", "anaphylaxis", "swelling", "itching", "intolerance",
    "nausea", "vomiting", "dizziness", "shock", "urticaria", "angioedema",
})

MEDICATION_SECTION_STOP_HEADERS = [
    "allerg", "labs", "lab ", "weight", "pharmacy", "insurance",
    "pregnant", "breastfeeding", "last updated", "prescriber",
]

LAB_VALUE_LINE = re.compile(
    r"\b(egfr|gfr|scr|creatinine|potassium|k\+|ml/min|mmol)\b",
    re.IGNORECASE,
)

SKIP_WORDS = {
    "openrx", "open", "patient", "doctor", "provider", "prescriber",
    "pharmacy", "address", "phone", "date", "dob", "name", "signature",
    "license", "allergies", "known", "drug", "drugs", "npi", "dea",
    "rxno", "refill", "refills", "quantity", "qty", "dispense",
    "directions", "insurance", "notes", "thank", "generated",
    "electronically", "computer", "list", "test", "data", "real", "daily",
    "take", "tablet", "tablets", "tabler", "capsule", "capsules", "capsul",
    "inhaler", "inhale", "spray", "nasal", "mouth", "oral", "daily",
    "twice", "once", "three", "times", "morning", "evening", "night",
    "bedtime", "with", "without", "food", "meals", "meal", "breakfast",
    "empty", "stomach", "before", "after", "each", "nostril",
    "needed", "puffs", "wheezing", "symptoms", "allergy",
    "mg", "mcg", "g", "ml", "units", "unit",
    "family", "health", "center", "wellness", "greenfield",
}

SALT_OR_FORM_WORDS = {
    "calcium", "sodium", "potassium", "besylate", "hydrochloride", "hcl",
    "phosphate", "sulfate", "succinate", "tartrate", "maleate", "mesylate",
    "fumarate", "acetate", "carbonate", "bicarbonate", "nitrate", "citrate",
    "er", "xr", "ec", "dr", "extended", "release", "delayed",
}

_MEDICATION_LLM_PROMPT = """\
You are a clinical pharmacist assistant. Your only job is to extract medication names \
from raw text (OCR output from prescriptions, medication lists, or discharge summaries).

Rules:
- Return ONLY a valid JSON array of medication name strings, nothing else.
- Include only the drug name — no dosages, frequencies, or instructions.
- Use the name exactly as it appears in the text (do not normalize brand vs generic).
- If no medications are found, return an empty array: []

Example output:
["Metformin", "Lisinopril", "Atorvastatin 40mg"]
"""


def process_input(file_path: str) -> dict:
    """
    Main entry point. Returns medications plus extracted patient context.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    raw_text = _extract_text(file_path)
    patient = extract_patient_context(raw_text)
    medications, method = _extract_medications(raw_text)

    return {
        "medications": medications,
        "patient": patient,
        "extraction_method": method,
        "raw_text_length": len(raw_text),
    }


def extract_medications_from_file(file_path: str) -> list[str]:
    """Backward-compatible helper returning medication names only."""
    return [
        item["name"] if isinstance(item, dict) else item
        for item in process_input(file_path)["medications"]
    ]


# Short aliases (Na, Ca) collide with ordinary prose ("CA 125", "ca."), so they
# require an explicit separator; full analyte names do not.
_LAB_OBSERVATION_PATTERNS = {
    "egfr": (r"\b(?:egfr|gfr)\s*[:\-]?\s*(\d{1,3}(?:\.\d+)?)", "eGFR"),
    "creatinine": (r"\b(?:creatinine|scr)\s*[:\-]?\s*(\d+(?:\.\d+)?)", "Creatinine"),
    "potassium": (r"\b(?:potassium|k\+)\s*[:\-]?\s*(\d+(?:\.\d+)?)", "Potassium"),
    "inr": (r"\b(?:inr)\s*[:\-]?\s*(\d+(?:\.\d+)?)", "INR"),
    "sodium": (r"\b(?:sodium\s*[:\-]?|na\+?\s*[:\-])\s*(\d{2,3}(?:\.\d+)?)", "Sodium"),
    "calcium": (r"\b(?:calcium\s*[:\-]?|ca\s*[:\-])\s*(\d+(?:\.\d+)?)", "Calcium"),
}

# Lines that state thresholds, goals, or reference ranges rather than measured
# results ("hold metformin if eGFR below 30", "reference range 3.5-5.0").
_NON_RESULT_LINE_RE = re.compile(
    r"\b(?:if|when|unless|until|below|above|under|over|less than|greater than|"
    r"at least|goal|target|hold|avoid|range|reference|normal|threshold)\b",
    re.IGNORECASE,
)

# "Labs (03/2026)" / "Labs (03/15/2026)" section headers carry the draw date
# for subsequent result lines until the next dated Labs header.
_LAB_HEADER_DATE_RE = re.compile(
    r"\blabs?\b[^\n]{0,60}?\((\d{1,2}/\d{4}|\d{1,2}/\d{1,2}/\d{2,4})\)",
    re.IGNORECASE,
)


def _collect_lab_observations(text: str) -> list[dict]:
    """Collect ALL occurrences of key labs so conflicting values are detectable.

    ``labs`` keeps a single scalar per analyte; this keeps the full set of
    readings seen in the document so the consistency engine can spot
    contradictions (e.g. eGFR 28 in one section, 72 in another).

    Scans line by line and skips lines that read like thresholds or reference
    ranges rather than results — treating "hold if eGFR below 30" as an
    observation would fabricate a conflict against the real reading. Skipping
    is deliberately conservative: a dropped genuine reading only means one
    fewer observation, while a fabricated one creates a false conflict.

    When a dated Labs header is present, each observation inherits that date
    so discordant serial labs are labeled with when they were drawn.
    """
    observations: list[dict] = []
    current_date: str | None = None
    for line in text.splitlines():
        header = _LAB_HEADER_DATE_RE.search(line)
        if header:
            current_date = header.group(1)
        if _NON_RESULT_LINE_RE.search(line):
            continue
        for lab, (pattern, label) in _LAB_OBSERVATION_PATTERNS.items():
            for match in re.finditer(pattern, line, re.IGNORECASE):
                try:
                    value = float(match.group(1))
                except (TypeError, ValueError):
                    continue
                obs = {"lab": lab, "label": label, "value": value}
                if current_date:
                    obs["date"] = current_date
                observations.append(obs)
    return observations


def extract_patient_context(text: str) -> dict:
    """Parse demographics, conditions, allergies, and insurance from upload text."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    patient = {
        "name": None,
        "age": None,
        "dob": None,
        "sex": None,
        "pregnant": None,
        "smoking": None,
        "conditions": [],
        "allergies": [],
        "insurance": None,
        "labs": {},
        "vitals": {},
    }

    name_match = re.search(
        r"(?:patient(?:\s*name)?|name)\s*[:\-]\s*(.+)",
        text,
        re.IGNORECASE,
    )
    if name_match:
        patient["name"] = name_match.group(1).strip()
    if not patient["name"]:
        table_name = _parse_table_field_value(
            lines,
            "patient",
            skip_values={"field", "value", "name"},
        )
        if table_name:
            patient["name"] = table_name

    dob_match = re.search(
        r"(?:dob|date of birth)\s*[:\-]\s*(\d{1,2}/\d{1,2}/\d{2,4})",
        text,
        re.IGNORECASE,
    )
    if dob_match:
        patient["dob"] = dob_match.group(1).strip()

    age_match = re.search(r"\bage\s*[:\-]?\s*(\d{1,3})\b", text, re.IGNORECASE)
    if age_match:
        patient["age"] = int(age_match.group(1))

    sex_match = re.search(
        r"\b(?:sex|gender)\s*[:\-]\s*(male|female|man|woman|m|f)\b",
        text,
        re.IGNORECASE,
    )
    if sex_match:
        token = sex_match.group(1).lower()
        patient["sex"] = "female" if token in {"female", "woman", "f"} else "male"
    else:
        for index, line in enumerate(lines):
            if line.strip().lower() == "sex" and index + 1 < len(lines):
                token = lines[index + 1].strip().lower()
                if token in {"female", "woman", "f", "male", "man", "m"}:
                    patient["sex"] = "female" if token in {"female", "woman", "f"} else "male"
                    break

    pregnant_flag = _parse_yes_no_table_field(lines, "pregnant")
    if pregnant_flag is True or pregnant_flag is False:
        patient["pregnant"] = pregnant_flag
    elif pregnant_flag == "unknown":
        patient["pregnant"] = None
    elif re.search(r"\b(not pregnant|no pregnancy|pregnant\s+no)\b", text, re.IGNORECASE):
        patient["pregnant"] = False
    elif re.search(r"\b(currently pregnant|is pregnant|patient is pregnant|gravid)\b", text, re.IGNORECASE):
        patient["pregnant"] = True

    trimester_match = re.search(
        r"\b(?:first|1st|second|2nd|third|3rd)\s+trimester\b",
        text,
        re.IGNORECASE,
    )
    if trimester_match:
        token = trimester_match.group(1).lower()
        if token in {"first", "1st"}:
            patient["pregnancy_trimester"] = 1
        elif token in {"second", "2nd"}:
            patient["pregnancy_trimester"] = 2
        else:
            patient["pregnancy_trimester"] = 3
    else:
        trimester_num = re.search(r"\btrimester\s*(\d)\b", text, re.IGNORECASE)
        if trimester_num:
            patient["pregnancy_trimester"] = int(trimester_num.group(1))

    breastfeeding_flag = _parse_yes_no_table_field(lines, "breastfeeding")
    if breastfeeding_flag is True or breastfeeding_flag is False:
        patient["breastfeeding"] = breastfeeding_flag
    elif breastfeeding_flag == "unknown":
        patient["breastfeeding"] = None
    elif re.search(r"\b(not breastfeeding|formula fed|not nursing|breastfeeding\s+no)\b", text, re.IGNORECASE):
        patient["breastfeeding"] = False
    elif re.search(
        r"\b(currently breastfeeding|is breastfeeding|breast feeding|lactating|nursing(?:\s+mother)?)\b",
        text,
        re.IGNORECASE,
    ):
        patient["breastfeeding"] = True

    if re.search(r"\b(current smoker|tobacco use|smoking)\b", text, re.IGNORECASE):
        patient["smoking"] = True
    if re.search(r"\b(never smoker|non[- ]smoker|no tobacco)\b", text, re.IGNORECASE):
        patient["smoking"] = False

    labs = {}
    egfr_match = re.search(
        r"\b(?:egfr|gfr)\s*[:\-]?\s*(\d{1,3}(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if egfr_match:
        labs["egfr"] = float(egfr_match.group(1))

    creatinine_match = re.search(
        r"\b(?:creatinine|scr)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if creatinine_match:
        labs["creatinine"] = float(creatinine_match.group(1))

    potassium_match = re.search(
        r"\b(?:potassium|k\+|k)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(?:mmol/?l|meq/l)?\b",
        text,
        re.IGNORECASE,
    )
    if potassium_match:
        labs["potassium"] = float(potassium_match.group(1))

    alt_match = re.search(r"\b(?:alt|sgpt)\s*[:\-]?\s*(\d+(?:\.\d+)?)", text, re.IGNORECASE)
    if alt_match:
        labs["alt"] = float(alt_match.group(1))

    ast_match = re.search(r"\b(?:ast|sgot)\s*[:\-]?\s*(\d+(?:\.\d+)?)", text, re.IGNORECASE)
    if ast_match:
        labs["ast"] = float(ast_match.group(1))

    bilirubin_match = re.search(
        r"\b(?:bilirubin|total bilirubin)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if bilirubin_match:
        labs["bilirubin"] = float(bilirubin_match.group(1))

    albumin_match = re.search(r"\b(?:albumin)\s*[:\-]?\s*(\d+(?:\.\d+)?)", text, re.IGNORECASE)
    if albumin_match:
        labs["albumin"] = float(albumin_match.group(1))

    inr_match = re.search(r"\b(?:inr)\s*[:\-]?\s*(\d+(?:\.\d+)?)", text, re.IGNORECASE)
    if inr_match:
        labs["inr"] = float(inr_match.group(1))

    ascites_match = re.search(
        r"\bascites\s*(?:grade)?\s*[:\-]?\s*(none|absent|mild|moderate|severe|\d)\b",
        text,
        re.IGNORECASE,
    )
    if ascites_match:
        labs["ascites_grade"] = ascites_match.group(1).lower()
    elif re.search(r"\bno ascites\b", text, re.IGNORECASE):
        labs["ascites_grade"] = "none"

    enceph_match = re.search(
        r"\b(?:encephalopathy|he)\s*(?:grade)?\s*[:\-]?\s*(none|absent|grade\s*[1-4]|\d|mild|moderate|severe)\b",
        text,
        re.IGNORECASE,
    )
    if enceph_match:
        labs["encephalopathy_grade"] = enceph_match.group(1).lower()
    elif re.search(r"\bno encephalopathy\b", text, re.IGNORECASE):
        labs["encephalopathy_grade"] = "none"

    digoxin_level_match = re.search(
        r"\b(?:digoxin(?:\s*level)?|dig level)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if digoxin_level_match:
        labs["digoxin_level"] = float(digoxin_level_match.group(1))

    vanco_trough_match = re.search(
        r"\b(?:vancomycin(?:\s*trough)?|vanco(?:\s*trough)?)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if vanco_trough_match:
        labs["vancomycin_trough"] = float(vanco_trough_match.group(1))

    lithium_level_match = re.search(
        r"\b(?:lithium(?:\s*level)?)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if lithium_level_match:
        labs["lithium_level"] = float(lithium_level_match.group(1))

    calcium_match = re.search(
        r"\b(?:calcium|ca)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if calcium_match:
        labs["calcium"] = float(calcium_match.group(1))

    magnesium_match = re.search(
        r"\b(?:magnesium|serum magnesium)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if magnesium_match:
        labs["magnesium"] = float(magnesium_match.group(1))

    phosphorus_match = re.search(
        r"\b(?:phosphorus|phosphate|phos)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if phosphorus_match:
        labs["phosphorus"] = float(phosphorus_match.group(1))

    sodium_match = re.search(
        r"\b(?:sodium|na)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if sodium_match:
        labs["sodium"] = float(sodium_match.group(1))

    phenytoin_match = re.search(
        r"\b(?:phenytoin(?:\s*level)?|dilantin level)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if phenytoin_match:
        labs["phenytoin_level"] = float(phenytoin_match.group(1))

    valproate_match = re.search(
        r"\b(?:valproate(?:\s*level)?|valproic(?:\s*level)?|depakote level)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if valproate_match:
        labs["valproate_level"] = float(valproate_match.group(1))

    carbamazepine_match = re.search(
        r"\b(?:carbamazepine(?:\s*level)?|tegretol level)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if carbamazepine_match:
        labs["carbamazepine_level"] = float(carbamazepine_match.group(1))

    theophylline_match = re.search(
        r"\b(?:theophylline(?:\s*level)?)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if theophylline_match:
        labs["theophylline_level"] = float(theophylline_match.group(1))

    if labs:
        patient["labs"] = labs

    lab_observations = _collect_lab_observations(text)
    if lab_observations:
        patient["lab_observations"] = lab_observations

    pgx = {}
    pgx_patterns = {
        "cyp2d6_poor_metabolizer": r"cyp2d6\s*(?:poor|pm)\s*metabolizer",
        "cyp2d6_ultrarapid_metabolizer": r"cyp2d6\s*(?:ultrarapid|um)\s*metabolizer",
        "cyp2c19_poor_metabolizer": r"cyp2c19\s*(?:poor|pm)\s*metabolizer",
        "tpmt_low_activity": r"tpmt\s*(?:low|deficient|deficiency)",
        "hla_b5701_positive": r"hla-b\*?5701\s*positive",
        "hla_b1502_positive": r"hla-b\*?1502\s*positive",
    }
    lower_text = text.lower()
    for key, pattern in pgx_patterns.items():
        if re.search(pattern, lower_text, re.IGNORECASE):
            pgx[key] = True
    if pgx:
        patient["pharmacogenomics"] = pgx

    if re.search(r"\b(hemodialysis|on dialysis|dialysis patient)\b", text, re.IGNORECASE):
        patient["on_dialysis"] = True
    if re.search(r"\bperitoneal dialysis\b", text, re.IGNORECASE):
        patient["on_dialysis"] = True
        patient["dialysis_type"] = "pd"
    elif patient.get("on_dialysis"):
        patient["dialysis_type"] = "hd"

    vitals = {}
    weight_match = re.search(
        r"\b(?:weight|wt)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(kg|lbs?|pounds?)?\b",
        text,
        re.IGNORECASE,
    )
    if weight_match:
        weight_val = float(weight_match.group(1))
        unit = (weight_match.group(2) or "kg").lower()
        if unit in {"lb", "lbs", "pound", "pounds"}:
            weight_val *= 0.453592
        vitals["weight_kg"] = round(weight_val, 1)

    height_match = re.search(
        r"\b(?:height|ht)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(cm|m|in|inches|\"|ft|'|\d+'\d+\")?\b",
        text,
        re.IGNORECASE,
    )
    if height_match:
        height_val = float(height_match.group(1))
        unit = (height_match.group(2) or "cm").lower()
        if unit in {"m", "meter", "meters"}:
            height_val *= 100
        elif unit in {"in", "inch", "inches", '"'}:
            height_val *= 2.54
        elif unit in {"ft", "'"}:
            height_val *= 30.48
        vitals["height_cm"] = round(height_val, 1)

    tc_match = re.search(
        r"\b(?:total cholesterol|total chol|tc)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if tc_match:
        vitals["total_cholesterol_mg_dl"] = float(tc_match.group(1))

    hdl_match = re.search(
        r"\bhdl(?:\s*cholesterol)?\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if hdl_match:
        vitals["hdl_mg_dl"] = float(hdl_match.group(1))

    bp_match = re.search(
        r"\b(?:blood pressure|bp|systolic(?:\s*bp)?)\s*[:\-]?\s*(\d{2,3})(?:\s*/\s*(\d{2,3}))?",
        text,
        re.IGNORECASE,
    )
    if bp_match:
        vitals["systolic_bp_mmhg"] = int(bp_match.group(1))

    if re.search(
        r"\b(on antihypertensive|bp treated|treated for hypertension|hypertension treated)\b",
        text,
        re.IGNORECASE,
    ):
        vitals["bp_treated"] = True

    if vitals:
        patient["vitals"] = vitals

    supplement_hits = []
    supplement_patterns = [
        ("st john", "St John's wort"),
        ("hypericum", "St John's wort"),
        ("ginkgo", "Ginkgo biloba"),
        ("garlic supplement", "Garlic supplement"),
        ("ginseng", "Ginseng"),
        ("kava", "Kava"),
        ("coenzyme q10", "CoQ10"),
        ("coq10", "CoQ10"),
    ]
    lower_text = text.lower()
    for pattern, label in supplement_patterns:
        if pattern in lower_text:
            supplement_hits.append(label)
    patient["supplements"] = _dedupe_preserve_order(supplement_hits)

    patient["conditions"] = _sanitize_section_items(
        _extract_section_items(
        lines,
        section_headers=[
            "medical history", "conditions", "diagnoses", "problem list",
            "indications on file",
        ],
        stop_headers=[
            "current medications", "medications", "allerg", "pharmacy", "insurance",
            "labs", "lab results", "laboratory", "vitals", "clinical note",
        ],
        ),
    )

    patient["allergies"] = _sanitize_allergy_items(
        _extract_section_items(
            lines,
            section_headers=["allergies", "allergy", "known allergies", "drug allergies"],
            stop_headers=ALLERGY_SECTION_STOP_HEADERS,
        )
    )

    patient["insurance"] = _extract_insurance(text)
    return apply_reproductive_sex_guards(patient)


def _parse_table_field_value(
    lines: list[str],
    field_name: str,
    *,
    skip_values: set[str] | None = None,
) -> str | None:
    """Parse table-style uploads where the value is on the line after the field label."""
    target = field_name.strip().lower()
    skip = {item.strip().lower() for item in (skip_values or set()) if item}
    for index, line in enumerate(lines):
        if line.strip().lower() != target:
            continue
        if index + 1 >= len(lines):
            return None
        value = lines[index + 1].strip()
        if not value or value.lower() in skip:
            return None
        return value
    return None


_UNKNOWN_FIELD_VALUES = {
    "unknown", "unk", "u", "n/a", "na", "not documented", "not recorded",
    "not reported", "not available", "not assessed", "declined", "pending", "?",
}


def _classify_yes_no(value: str | None) -> bool | str:
    """Classify a field value as True/False or the ``"unknown"`` sentinel."""
    v = (value or "").strip().lower()
    if v in {"yes", "true", "y"}:
        return True
    if v in {"no", "false", "n"}:
        return False
    return "unknown"


def _parse_yes_no_table_field(lines: list[str], field_name: str) -> bool | str | None:
    """Parse yes/no fields in both inline (``Field: value``) and table (``Field``
    then value on the next line) uploads.

    Returns True/False for an explicit yes/no, the sentinel ``"unknown"`` when the
    field is present but the value is missing or non-committal (so callers must not
    guess), or ``None`` when the field label is absent entirely.
    """
    target = field_name.strip().lower()
    inline_re = re.compile(rf"^{re.escape(target)}\s*[:\-]\s*(.+)$", re.IGNORECASE)
    for index, line in enumerate(lines):
        stripped = line.strip()
        inline = inline_re.match(stripped)
        if inline:
            return _classify_yes_no(inline.group(1))
        if stripped.lower() == target:
            value = lines[index + 1].strip() if index + 1 < len(lines) else ""
            return _classify_yes_no(value)
    return None


def _is_table_header_junk(text: str) -> bool:
    norm = text.strip().lower()
    if not norm:
        return True
    if norm in ALLERGY_JUNK_TERMS or norm in TABLE_HEADER_BLOCKLIST:
        return True
    if norm in ALLERGY_REACTION_DESCRIPTOR_TERMS:
        return True
    if LAB_VALUE_LINE.search(text):
        return True
    if re.match(r"^\d", norm):
        return True
    return len(norm) <= 2


def _sanitize_section_items(items: list[str]) -> list[str]:
    cleaned: list[str] = []
    for item in items:
        text = item.strip()
        if _is_table_header_junk(text):
            continue
        cleaned.append(text)
    return _dedupe_preserve_order(cleaned)


def _sanitize_allergy_items(items: list[str]) -> list[str]:
    return _sanitize_section_items(items)


def _extract_section_items(
    lines: list[str],
    section_headers: list[str],
    stop_headers: list[str],
) -> list[str]:
    items = []
    in_section = False

    for line in lines:
        lower = line.lower()

        if any(header in lower for header in stop_headers) and in_section:
            break

        if any(header in lower for header in section_headers):
            in_section = True
            inline = re.sub(r"^[^:]*:\s*", "", line, flags=re.IGNORECASE).strip()
            if inline and inline.lower() not in section_headers:
                items.extend(_split_list_items(inline))
            continue

        if not in_section:
            continue

        if lower.startswith(("current medications", "medications")):
            break

        items.extend(_split_list_items(line))

    return _dedupe_preserve_order(items)


def _split_list_items(line: str) -> list[str]:
    line = re.sub(r"^\d+[\).\-\s]+", "", line).strip()
    line = re.sub(r"^[-*•]\s*", "", line).strip()

    if not line:
        return []

    if "(" in line and line.endswith(")"):
        return [line.strip()]

    return [part.strip() for part in re.split(r"[;,]", line) if part.strip()]


def _extract_insurance(text: str) -> dict | None:
    insurance = {}

    company_match = re.search(
        r"(?:insurance(?:\s*company)?|payer|plan\s*name)\s*[:\-]\s*(.+)",
        text,
        re.IGNORECASE,
    )
    if company_match:
        insurance["company"] = company_match.group(1).strip()

    plan_type_match = re.search(
        r"(?:plan\s*type|coverage\s*type)\s*[:\-]\s*(.+)",
        text,
        re.IGNORECASE,
    )
    if plan_type_match:
        insurance["plan_type"] = plan_type_match.group(1).strip()

    state_match = re.search(
        r"(?:insurance\s*)?state\s*[:\-]\s*([A-Z]{2})\b",
        text,
        re.IGNORECASE,
    )
    if state_match:
        insurance["state"] = state_match.group(1).upper()

    for keyword in ["medicaid", "medicare", "aetna", "blue cross", "cigna", "humana", "united"]:
        if keyword in text.lower() and "company" not in insurance:
            insurance["company"] = keyword.title()
            break

    if "ppo" in text.lower() and "plan_type" not in insurance:
        insurance["plan_type"] = "PPO"
    if "hmo" in text.lower() and "plan_type" not in insurance:
        insurance["plan_type"] = "HMO"

    return insurance or None


MEDICATION_LOOKUP_ALIASES = {
    "tmp-smx": "trimethoprim-sulfamethoxazole",
    "tmp smx": "trimethoprim-sulfamethoxazole",
    "bactrim": "trimethoprim-sulfamethoxazole",
    "septra": "trimethoprim-sulfamethoxazole",
}


def _is_medication_section_header(line: str) -> bool:
    """True for medication section titles — not document titles like 'Medication List Summary'."""
    lower = " ".join(line.strip().lower().split())
    if lower in {"current medications", "medications", "medication list"}:
        return True
    if lower.startswith("current medications"):
        return True
    if lower.startswith("medications ") or lower.startswith("medications·"):
        return True
    return False


def _clean_drug_lookup_name(line: str) -> str:
    line = re.sub(r"\bx\d+\s*(days?|d)\b", "", line, flags=re.IGNORECASE).strip()
    name = re.split(r"\s+\d", line)[0].strip()
    name = re.sub(r"[^a-zA-Z\s\-/]", "", name).strip()
    name = re.sub(
        r"\s+(DS|BID|TID|QID|QHS|QAM|QPM|daily|nightly|prn)\b.*$",
        "",
        name,
        flags=re.IGNORECASE,
    ).strip()
    alias = MEDICATION_LOOKUP_ALIASES.get(name.lower())
    if alias:
        return alias
    if "tmp-smx" in name.lower() or "tmp smx" in name.lower():
        return "trimethoprim-sulfamethoxazole"
    return name


def _extract_medication_blocks(raw_text: str) -> list[dict]:
    lines = [line.rstrip() for line in raw_text.splitlines()]
    blocks = []
    current = None
    in_section = False

    # ``Prescriber`` commonly appears beside every medication in pharmacy
    # profile exports. It is row metadata, not the end of the medication list.
    # Treating it as a stop header caused PDF profiles to return only the first
    # medication and OCR text to abandon the structured parser before item 1.
    stop_headers = ["allerg", "pharmacy", "insurance", "last updated", "additional patient"]

    for line in lines:
        stripped = line.strip()
        lower = stripped.lower()

        if _is_medication_section_header(stripped):
            in_section = True
            continue

        if in_section and any(header in lower for header in stop_headers):
            break

        numbered = NUMBERED_MEDICATION_LINE.match(stripped)
        if in_section and numbered:
            if current:
                blocks.append(current)
            drug_line = numbered.group(1).strip()
            current = {
                "raw_line": drug_line,
                "name": _clean_drug_lookup_name(drug_line),
                "sig_lines": [],
            }
            continue

        if in_section and current and stripped:
            if DOSAGE_PATTERN.search(stripped) or lower.startswith("take "):
                current["sig_lines"].append(stripped)

    if current:
        blocks.append(current)

    for block in blocks:
        block["sig"] = parse_medication_sig(block["raw_line"], block.get("sig_lines"))
    return [block for block in blocks if block.get("name")]


def _looks_like_drug_name_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) < 3:
        return False
    lower = stripped.lower()
    if lower in MEDICATION_TABLE_HEADER_LINES or lower in TABLE_HEADER_BLOCKLIST:
        return False
    if lower in COLUMNAR_META_LINES:
        return False
    if STRENGTH_LINE.match(stripped) or DOSAGE_PATTERN.search(stripped):
        return False
    if lower.startswith("take "):
        return False
    if LAB_VALUE_LINE.search(stripped):
        return False
    if any(stop in lower for stop in MEDICATION_SECTION_STOP_HEADERS):
        return False
    # Prefer alpha drug labels over numeric/meta rows.
    letters = sum(ch.isalpha() for ch in stripped)
    return letters >= 3


def _extract_columnar_medication_blocks(raw_text: str) -> list[dict]:
    """
    Parse PDF/table exports where each med is:

        Warfarin
        5 mg tablet
        Take 1 tablet by mouth once daily
    """
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    blocks: list[dict] = []
    in_section = False
    i = 0

    while i < len(lines):
        lower = lines[i].lower()
        if _is_medication_section_header(lines[i]):
            in_section = True
            i += 1
            continue
        if not in_section:
            i += 1
            continue
        if any(stop in lower for stop in (
            "allerg",
            "pharmacy",
            "insurance",
            "last updated",
            "additional patient",
            "medical conditions",
            "renal function",
        )):
            break
        if lower in MEDICATION_TABLE_HEADER_LINES:
            i += 1
            continue

        if not _looks_like_drug_name_line(lines[i]):
            i += 1
            continue

        drug_name = lines[i]
        i += 1
        strength_parts: list[str] = []
        sig_lines: list[str] = []

        while i < len(lines):
            candidate = lines[i]
            candidate_lower = candidate.lower()
            if any(stop in candidate_lower for stop in (
                "allerg",
                "additional patient",
                "medical conditions",
                "renal function",
            )):
                break
            if _looks_like_drug_name_line(candidate) and not STRENGTH_LINE.match(candidate):
                break
            # Only pure strength/form lines (e.g. "5 mg tablet"). Do not treat
            # one-line meds like "Diazepam 5 mg nightly" as columnar strength.
            if STRENGTH_LINE.match(candidate):
                strength_parts.append(candidate)
                i += 1
                continue
            if candidate_lower.startswith("take ") or candidate_lower.startswith("sig"):
                sig_lines.append(candidate)
                i += 1
                continue
            break

        # Columnar rows should include a strength/form line; skip orphan labels.
        if not strength_parts:
            continue

        raw_line = " ".join([drug_name, *strength_parts]).strip()
        blocks.append({
            "raw_line": raw_line,
            "name": _clean_drug_lookup_name(drug_name),
            "sig_lines": sig_lines + strength_parts,
        })

    for block in blocks:
        block["sig"] = parse_medication_sig(block["raw_line"], block.get("sig_lines"))
    return [block for block in blocks if block.get("name") and block["name"].lower() not in {"mg", "tablet", "capsule"}]


def _wrap_medication_entries(items: list[str]) -> list[dict]:
    from backend.services.med_name_normalize import normalize_medication_name

    wrapped = []
    for item in items:
        item = item.strip()
        if not item:
            continue
        # Clean SPL/intake typos for patient-facing raw_line; keep source for provenance.
        norm = normalize_medication_name(item)
        display = norm["display_name"] or item
        entry = {
            "name": _clean_drug_lookup_name(display),
            "raw_line": display,
            "sig": parse_medication_sig(item),
        }
        if norm["normalized"]:
            entry["source_name"] = norm["source_name"]
            entry["name_normalized"] = True
            entry["normalization_reason"] = norm["normalization_reason"]
        wrapped.append(entry)
    return wrapped


def _extract_medications_from_named_section(raw_text: str) -> list[str]:
    """Extract medication lines listed under a Medications header (common in PDF tables)."""
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    items: list[str] = []
    in_section = False

    for line in lines:
        lower = line.lower()
        if lower in {"medications", "medication list", "current medications"} or _is_medication_section_header(line):
            in_section = True
            continue
        if not in_section:
            continue
        if any(stop in lower for stop in MEDICATION_SECTION_STOP_HEADERS):
            break
        if lower in {"field", "value", "medications", "medication", "medication list"}:
            continue
        if LAB_VALUE_LINE.search(line):
            continue
        items.append(line)

    return _dedupe_preserve_order(items)


def _extract_medications(raw_text: str) -> tuple[list[dict], str]:
    structured = _extract_medication_blocks(raw_text)
    if structured:
        return structured, "structured_blocks"

    columnar = _extract_columnar_medication_blocks(raw_text)
    if columnar:
        return columnar, "columnar_table"

    section_meds = _extract_medications_from_named_section(raw_text)
    if section_meds:
        return _wrap_medication_entries(section_meds), "medication_section"

    use_llm = os.environ.get("USE_LLM_EXTRACTION", "true").lower() == "true"
    groq_key_present = bool(os.environ.get("GROQ_API_KEY"))

    if use_llm and groq_key_present:
        print("  [input] Using Groq LLM extraction")
        medications = _llm_extract(raw_text)
        if medications:
            return _wrap_medication_entries(medications), "groq_llm"
        print("  [input] LLM returned empty — falling back to regex")
    elif use_llm and not groq_key_present:
        print("  [input] GROQ_API_KEY not set — falling back to regex")
    else:
        print("  [input] Using regex extraction")

    regex_meds = _regex_extract_dosage_lines(raw_text)
    if regex_meds:
        return _wrap_medication_entries(regex_meds), "dosage_regex"

    candidates = extract_candidate_terms(raw_text)
    print(f"  [input] Regex found nothing — trying OCR candidates ({len(candidates)})")
    return _wrap_medication_entries(candidates), "ocr_candidates"


def _get_groq_client():
    global _groq_client
    if _groq_client is None:
        from groq import Groq
        _groq_client = Groq(api_key=os.environ["GROQ_API_KEY"])
    return _groq_client


def _llm_extract(raw_text: str) -> list[str]:
    try:
        client = _get_groq_client()
        response = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": _MEDICATION_LLM_PROMPT},
                {"role": "user", "content": raw_text},
            ],
            temperature=0,
            max_tokens=512,
        )
        content = response.choices[0].message.content.strip()
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.MULTILINE).strip()

        medications = json.loads(content)
        if not isinstance(medications, list):
            raise ValueError("LLM did not return a JSON array")

        cleaned = [
            re.sub(r"[^a-zA-Z\s\-]", "", re.split(r"\s+\d", item)[0].strip()).strip()
            for item in medications
            if isinstance(item, str)
        ]
        return _dedupe_preserve_order([item for item in cleaned if item])
    except Exception as exc:
        print(f"  [input] Groq extraction failed: {exc}")
        return []


def _regex_extract_dosage_lines(text: str) -> list[str]:
    found = []

    for line in text.split("\n"):
        line = line.strip()
        if not line or len(line) < 3:
            continue
        if any(kw in line.lower() for kw in MED_LINE_SKIP_KEYWORDS):
            continue
        if LAB_VALUE_LINE.search(line):
            continue
        if not DOSAGE_PATTERN.search(line):
            continue

        name = re.split(r"\s+\d", line)[0].strip()
        name = re.sub(r"[^a-zA-Z\s\-]", "", name).strip()
        if name and len(name) > 2:
            found.append(name)

    return _dedupe_preserve_order(found)


def extract_candidate_terms(raw_text: str) -> list[str]:
    """Fan OCR candidate extraction — phrases validated later in normalize.py."""
    candidates = []
    seen = set()

    for line in raw_text.splitlines():
        line = _clean_line(line)
        if not line or _should_skip_line(line):
            continue

        tokens = _tokenize(line)
        if not tokens:
            continue

        for n in range(3, 1, -1):
            for i in range(len(tokens) - n + 1):
                phrase_tokens = tokens[i:i + n]
                phrase = " ".join(phrase_tokens)
                if _phrase_contains_skip_word(phrase):
                    continue
                if all(_is_salt_or_form_word(token) for token in phrase_tokens):
                    continue
                _add_candidate(candidates, seen, phrase)

        for token in tokens:
            if _is_salt_or_form_word(token):
                continue
            _add_candidate(candidates, seen, token)

        if len(candidates) >= MAX_CANDIDATES:
            break

    return candidates[:MAX_CANDIDATES]


def _extract_text(file_path: str) -> str:
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".pdf":
        return _text_from_pdf(file_path)
    if ext == ".txt":
        with open(file_path, encoding="utf-8") as f:
            return f.read()
    if ext in SUPPORTED_IMAGE_EXTS:
        return _text_from_image(file_path)

    raise ValueError(f"Unsupported file type: {ext}. Use PDF, TXT, JPG, JPEG, PNG, WEBP, or TIFF.")


def _text_from_pdf(file_path: str) -> str:
    text_parts = []
    try:
        with fitz.open(file_path) as doc:
            for page in doc:
                extracted = page.get_text()
                if len(extracted.strip()) < MIN_PDF_TEXT_CHARS:
                    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                    ocr_text = _ocr_image(image)
                    extracted = "\n".join(part for part in (extracted, ocr_text) if part.strip())
                text_parts.append(extracted)
    except Exception as exc:
        raise ValueError(
            "Could not read this PDF. Upload a valid PDF prescription or medication list."
        ) from exc
    return "\n".join(text_parts)


def _text_from_image(file_path: str) -> str:
    try:
        with Image.open(file_path) as image:
            image.load()
            if image.mode != "RGB":
                image = image.convert("RGB")
            return _ocr_image(image)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            "Could not read this image. Upload a valid PNG or JPEG prescription photo."
        ) from exc


def _ocr_image(image: Image.Image) -> str:
    if not _tesseract:
        raise ValueError(
            "OCR is unavailable because Tesseract is not installed. "
            "Install Tesseract and restart the OpenRx backend."
        )
    prepared = ImageOps.exif_transpose(image).convert("L")
    if prepared.width < MIN_OCR_WIDTH:
        scale = MIN_OCR_WIDTH / prepared.width
        prepared = prepared.resize(
            (MIN_OCR_WIDTH, max(1, round(prepared.height * scale))),
            Image.Resampling.LANCZOS,
        )
    prepared = ImageOps.autocontrast(prepared)
    text = pytesseract.image_to_string(prepared, config="--psm 6")
    # OCR commonly joins a salt/form suffix to the dose ("HCl500 mg"),
    # which prevents the dosage-line parser from recognizing the medication.
    text = re.sub(
        r"(?<=[A-Za-z])(?=\d+(?:\.\d+)?\s*(?:mg|mcg|ml|g|units?)\b)",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\bHCI[Ll]?(?=\s+\d)", "HCl", text)


def _clean_line(line: str) -> str:
    line = line.strip()
    line = re.sub(r"([A-Za-z])(\d)", r"\1 \2", line)
    line = re.sub(r"(\d)([A-Za-z])", r"\1 \2", line)
    line = re.sub(r"[^A-Za-z0-9\s\-/]", " ", line)
    return re.sub(r"\s+", " ", line).strip()


def _tokenize(line: str) -> list[str]:
    tokens = []
    for token in line.split():
        token = token.strip("-/ ")
        if token and not _should_skip_token(token):
            tokens.append(token)
    return tokens


def _should_skip_line(line: str) -> bool:
    lower = line.lower()
    admin_patterns = [
        "patient name", "patient medication list", "generated test data",
        "not real", "date of birth", "prescriber signature",
        "notes to pharmacy", "computer generated", "no signature required",
        "medical history", "allergies", "pharmacy", "last updated",
    ]
    return any(pattern in lower for pattern in admin_patterns)


def _should_skip_token(token: str) -> bool:
    lower = token.lower()
    if len(lower) < MIN_CANDIDATE_LEN or lower in SKIP_WORDS:
        return True
    if re.fullmatch(r"\d+", lower):
        return True
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", lower):
        return True
    if re.fullmatch(r"[a-z]*\d+[a-z0-9]*", lower):
        return True
    if re.search(r"\d", lower):
        return True
    return False


def _phrase_contains_skip_word(phrase: str) -> bool:
    phrase_skip_words = {
        "mg", "mcg", "g", "ml", "unit", "units", "tablet", "tablets",
        "capsule", "capsules", "once", "twice", "daily", "bedtime",
        "breakfast", "before", "after", "with", "without", "meals",
        "meal", "mouth", "oral", "take",
    }
    return any(word in phrase_skip_words for word in phrase.lower().split())


def _is_salt_or_form_word(token: str) -> bool:
    return token.lower() in SALT_OR_FORM_WORDS


def _add_candidate(candidates: list[str], seen: set[str], candidate: str) -> None:
    candidate = candidate.strip()
    if len(candidate) < MIN_CANDIDATE_LEN or _phrase_contains_skip_word(candidate):
        return
    key = candidate.lower()
    if key in seen:
        return
    seen.add(key)
    candidates.append(candidate)


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen = set()
    unique = []
    for item in items:
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique
