"""
Layer 1 — Input Processing

Extracts medications and patient context from PDF, image, or plain-text uploads.

Extraction strategy (medications):
  1. Primary: Groq LLM (Llama 3.1 8B) when GROQ_API_KEY is set
  2. Fallback: dosage-line regex for structured lists
  3. Last resort: OCR candidate terms for noisy PDF/image text (Fan input branch)
"""

import json
import os
import re
import shutil

import fitz  # PyMuPDF
import pytesseract
from PIL import Image

_groq_client = None

MIN_CANDIDATE_LEN = 4
MAX_CANDIDATES = 150
SUPPORTED_IMAGE_EXTS = [".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"]

_tesseract = shutil.which("tesseract")
if _tesseract:
    pytesseract.pytesseract.tesseract_cmd = _tesseract
elif os.name == "nt":
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

DOSAGE_PATTERN = re.compile(
    r"\b\d+\.?\d*\s*(mg|mcg|ml|g|units?|tablets?|caps?|capsules?|patch)\b",
    re.IGNORECASE,
)

MED_LINE_SKIP_KEYWORDS = [
    "patient", "name", "date", "doctor", "address", "phone",
    "dob", "age", "refill", "prescriber", "pharmacy", "npi",
    "signature", "qty", "quantity", "dispense", "directions",
    "take", "sig:", "route", "insurance", "rx#", "rx ",
    "allerg", "medical history", "condition", "notes",
]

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
    return process_input(file_path)["medications"]


def extract_patient_context(text: str) -> dict:
    """Parse demographics, conditions, allergies, and insurance from upload text."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    patient = {
        "name": None,
        "age": None,
        "dob": None,
        "conditions": [],
        "allergies": [],
        "insurance": None,
    }

    name_match = re.search(
        r"(?:patient(?:\s*name)?|name)\s*[:\-]\s*(.+)",
        text,
        re.IGNORECASE,
    )
    if name_match:
        patient["name"] = name_match.group(1).strip()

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

    patient["conditions"] = _extract_section_items(
        lines,
        section_headers=["medical history", "conditions", "diagnoses", "problem list"],
        stop_headers=["current medications", "medications", "allerg", "pharmacy", "insurance"],
    )

    patient["allergies"] = _extract_section_items(
        lines,
        section_headers=["allergies", "allergy", "known allergies", "drug allergies"],
        stop_headers=["pharmacy", "insurance", "medications", "current medications", "last updated"],
    )

    patient["insurance"] = _extract_insurance(text)
    return patient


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


def _extract_medications(raw_text: str) -> tuple[list[str], str]:
    use_llm = os.environ.get("USE_LLM_EXTRACTION", "true").lower() == "true"
    groq_key_present = bool(os.environ.get("GROQ_API_KEY"))

    if use_llm and groq_key_present:
        print("  [input] Using Groq LLM extraction")
        medications = _llm_extract(raw_text)
        if medications:
            return medications, "groq_llm"
        print("  [input] LLM returned empty — falling back to regex")
    elif use_llm and not groq_key_present:
        print("  [input] GROQ_API_KEY not set — falling back to regex")
    else:
        print("  [input] Using regex extraction")

    regex_meds = _regex_extract_dosage_lines(raw_text)
    if regex_meds:
        return regex_meds, "dosage_regex"

    candidates = extract_candidate_terms(raw_text)
    print(f"  [input] Regex found nothing — trying OCR candidates ({len(candidates)})")
    return candidates, "ocr_candidates"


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

    raise ValueError(f"Unsupported file type: {ext}. Use PDF, TXT, JPG, PNG, or TIFF.")


def _text_from_pdf(file_path: str) -> str:
    doc = fitz.open(file_path)
    text_parts = [page.get_text() for page in doc]
    doc.close()
    return "\n".join(text_parts)


def _text_from_image(file_path: str) -> str:
    image = Image.open(file_path)
    if image.mode != "RGB":
        image = image.convert("RGB")
    return pytesseract.image_to_string(image, config="--psm 6")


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
