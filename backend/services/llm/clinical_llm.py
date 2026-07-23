"""Groq-backed helpers for explanations, Q&A, and note polish.

Deterministic engines decide *what* is true; this module only rewords it.
Prompts therefore always carry the engine output as the source of truth and
instruct the model not to add clinical claims beyond it.
"""

from __future__ import annotations

import json
import os
import re

_MODEL = "llama-3.1-8b-instant"
_client = None


def llm_available() -> bool:
    return bool(os.environ.get("GROQ_API_KEY"))


def _get_client():
    global _client
    if _client is None:
        from groq import Groq

        _client = Groq(api_key=os.environ["GROQ_API_KEY"])
    return _client


def _chat(system: str, user: str, *, max_tokens: int = 700) -> str | None:
    if not llm_available():
        return None
    try:
        response = _get_client().chat.completions.create(
            model=_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.2,
            max_tokens=max_tokens,
        )
        return (response.choices[0].message.content or "").strip() or None
    except Exception as exc:
        # Surface the failure in server logs; callers still degrade gracefully.
        print(f"  [llm] Groq request failed: {type(exc).__name__}: {exc}")
        return None


_EXPLAIN_SYSTEM = (
    "You are a clinical pharmacist explaining medication-review findings. "
    "You will receive a JSON list of recommendations produced by a deterministic "
    "clinical engine. For each, write ONE plain-language sentence (max 30 words) "
    "a patient could understand. Never add clinical claims, drugs, or numbers "
    "that are not in the input. Return ONLY a JSON object mapping each 'id' to "
    "its sentence."
)


def generate_action_explanations(actions: list[dict]) -> dict[str, str]:
    """Precompute patient-friendly one-liners for engine recommendations.

    Returns {} when the LLM is unavailable so callers can fall back to the
    engine's own reason text.
    """
    if not actions:
        return {}
    payload = [
        {
            "id": item.get("id"),
            "action": item.get("action"),
            "reason": item.get("reason"),
        }
        for item in actions
        if item.get("id")
    ]
    raw = _chat(_EXPLAIN_SYSTEM, json.dumps(payload), max_tokens=600)
    if not raw:
        return {}
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {
        str(key): str(value).strip()
        for key, value in parsed.items()
        if isinstance(value, str) and value.strip()
    }


_ASSISTANT_SYSTEM = (
    "You are the OpenRx review assistant. Answer the user's question using ONLY "
    "the medication-review context provided (findings, recommendations, cost "
    "estimates, data quality, and source_excerpts when present). When the user asks "
    "about cost or price, use the context.cost and patient_messages fields — those "
    "are cash/generic estimates, not insurance copays; say that clearly. Medications "
    "may be referred to by brand OR generic name — treat a brand name and its generic "
    "as the same drug (any terminology notes provided are authoritative), and answer "
    "directly about the drug without remarking that the brand name itself was not found. "
    "If source_excerpts is present, synthesize from any or all of those equal co-sources "
    "(DailyMed, MotherToBaby, MedlinePlus) — never invent beyond them, and do not treat "
    "one family as primary over another. Follow ask_grounding_note when present. "
    "For patients, remind them to discuss with a doctor or pharmacist. "
    "If the answer is genuinely not in the context, say so and suggest what data "
    "would be needed — do not guess. Audience: {audience}. "
    "Keep answers under 120 words. Never invent findings, drugs, lab values, or prices."
)

_MEDICATION_QUESTION_SYSTEM = (
    "You are OpenRx answering ONE patient medication question. Use ONLY "
    "label_excerpts, source_excerpts, patient_facts, and evidence in the JSON context "
    "— nothing else. Audience: {audience}. Keep answers under 120 words.\n\n"
    "Rules:\n"
    "- When source_excerpts includes DailyMed, MotherToBaby, and/or MedlinePlus, draw "
    "from any or all that apply as equal co-sources (no primary/supporting hierarchy).\n"
    "- Never invent missed-dose instructions, overdose advice, food timing, interactions, "
    "or safety details unless they appear verbatim or clearly in label_excerpts or "
    "source_excerpts.\n"
    "- Do NOT use generic missed-dose boilerplate (e.g. 'take it as soon as you remember', "
    "'skip the missed dose if it's almost time for the next one') unless label_excerpts "
    "explicitly contain that guidance.\n"
    "- Always check both FDA DailyMed (label_excerpts) and MedlinePlus (source_excerpts) "
    "for patient medication questions.\n"
    "- For patient follow-up questions, prefer MedlinePlus when it has pertinent guidance.\n"
    "- Give one concise answer with the single most helpful instruction. When sources "
    "disagree, use the clearer patient-facing guidance. Do not add extra background "
    "sentences (for example, 'may cause an upset stomach') when a direct instruction "
    "already answers the question.\n"
    "- If only one source has pertinent guidance, attribute and cite only that source. "
    "Do not mention that the other source is silent.\n"
    "- If label_gap is set and neither source answers the question, say the FDA label "
    "does not include that topic before using general counseling.\n"
    "- For food or timing questions, lead with a direct sentence such as "
    "\"Take this medicine with food or milk\" when the excerpts support it. "
    "Do not copy FAQ headings (for example, \"What special dietary instructions should I follow?\").\n"
    "- If the excerpts do not answer the question, say what is missing — do not guess.\n"
    "- Suggest discussing with a doctor or pharmacist for personal medical advice."
)


def _assistant_system_for_context(context: dict, *, audience: str) -> str:
    audience_label = (
        "a healthcare professional" if audience == "clinician" else "a patient (plain language, no jargon)"
    )
    if context.get("mode") == "medication_question":
        return _MEDICATION_QUESTION_SYSTEM.format(audience=audience_label)
    return _ASSISTANT_SYSTEM.format(audience=audience_label)


def answer_question(question: str, context: dict, *, audience: str = "clinician") -> str | None:
    """Live Q&A over a completed review. Returns None when LLM is unavailable."""
    from backend.services.llm.brand_map import terminology_notes

    system = _assistant_system_for_context(context, audience=audience)
    notes = terminology_notes(question, context)
    notes_block = (
        "Terminology notes:\n" + "\n".join(f"- {note}" for note in notes) + "\n\n"
        if notes
        else ""
    )
    user = (
        f"Review context (JSON):\n{json.dumps(context)[:12000]}\n\n"
        f"{notes_block}"
        f"Question: {question.strip()[:500]}"
    )
    return _chat(system, user, max_tokens=400)


def iter_answer_question(question: str, context: dict, *, audience: str = "clinician"):
    """Yield answer tokens for live review Q&A (SSE-friendly)."""
    if not llm_available():
        return
    from backend.services.llm.brand_map import terminology_notes

    system = _assistant_system_for_context(context, audience=audience)
    notes = terminology_notes(question, context)
    notes_block = (
        "Terminology notes:\n" + "\n".join(f"- {note}" for note in notes) + "\n\n"
        if notes
        else ""
    )
    user = (
        f"Review context (JSON):\n{json.dumps(context)[:12000]}\n\n"
        f"{notes_block}"
        f"Question: {question.strip()[:500]}"
    )
    try:
        stream = _get_client().chat.completions.create(
            model=_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.2,
            max_tokens=400,
            stream=True,
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta
    except Exception as exc:
        print(f"  [llm] Groq assistant stream failed: {type(exc).__name__}: {exc}")
        return


_NOTE_SYSTEM = (
    "You are a clinical documentation assistant. Improve the flow and concision "
    "of the draft note below WITHOUT changing any clinical content: keep every "
    "medication, dose, lab value, finding, and plan item exactly as stated, and "
    "keep the section structure. Return only the revised note text."
)


def polish_note(draft: str) -> str | None:
    """Optional LLM pass over a deterministic note draft."""
    if not (draft or "").strip():
        return None
    return _chat(_NOTE_SYSTEM, draft[:12000], max_tokens=1200)


def iter_polish_note(draft: str):
    """Yield text deltas while polishing a deterministic draft (SSE-friendly)."""
    if not llm_available() or not (draft or "").strip():
        return
    try:
        stream = _get_client().chat.completions.create(
            model=_MODEL,
            messages=[
                {"role": "system", "content": _NOTE_SYSTEM},
                {"role": "user", "content": draft[:12000]},
            ],
            temperature=0.2,
            max_tokens=1200,
            stream=True,
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta
    except Exception as exc:
        print(f"  [llm] Groq stream failed: {type(exc).__name__}: {exc}")
        return


_EXTRACT_SYSTEM = (
    "Extract a structured medication-review case from the clinician's free-text note. "
    "Return ONLY valid JSON with these keys: "
    "name (string|null), age (number|null), sex (male|female|null), "
    "medications (string array — one drug per entry with strength/sig when stated), "
    "conditions (string array), allergies (string array), "
    "pregnant (true|false|null), breastfeeding (true|false|null), "
    "labs (object of numeric labs: egfr, creatinine, potassium, inr, sodium when stated), "
    "weight_kg (number|null), "
    "summary (one short sentence restating what you extracted). "
    "Do not invent medications, labs, or diagnoses that are not implied by the text. "
    "If a field is unknown, use null or []."
)


def _heuristic_case_extract(text: str) -> dict:
    """Offline fallback when Groq is unavailable — best-effort structure only."""
    import re

    cleaned = (text or "").strip()
    age = None
    age_match = re.search(r"\b(\d{1,3})\s*(?:yo|y/o|year(?:s)?\s*old)\b", cleaned, re.I)
    if age_match:
        age = int(age_match.group(1))
    elif (age_match := re.search(r"\bage\s*[:\-]?\s*(\d{1,3})\b", cleaned, re.I)):
        age = int(age_match.group(1))

    sex = None
    shorthand = re.search(r"\b(\d{1,3})\s*([MF])\b", cleaned)
    if shorthand:
        n = int(shorthand.group(1))
        if 1 <= n <= 120:
            age = n
        sex = "female" if shorthand.group(2).upper() == "F" else "male"
    if re.search(r"\b(female|woman|she/her)\b", cleaned, re.I):
        sex = "female"
    elif re.search(r"\b(male|man|he/him)\b", cleaned, re.I):
        sex = "male"

    name = None
    name_match = re.search(
        r"(?:patient(?:\s*name)?|name)\s*[:\-]\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)",
        cleaned,
    )
    if name_match:
        name = name_match.group(1).strip()

    _DEMOGRAPHIC_LINE = re.compile(
        r"^(?:age|dob|date of birth|sex|gender|male|female|years?\s*old)\b",
        re.I,
    )
    _BARE_AGE = re.compile(r"^(\d{1,3})$")
    _DOSE_HINT = re.compile(r"\b(mg|mcg|tablet|capsule|units?|daily|bid|tid|qid|prn)\b", re.I)
    _MED_LINE = re.compile(r"^[A-Za-z][A-Za-z0-9\s\-\./']{1,60}$")
    _CASE_NARRATIVE = re.compile(r"\bwith\b.+?\bon\b", re.I)

    medications: list[str] = []
    bare_ages: list[int] = []

    on_match = re.search(
        r"\b(?:on|taking|medications?:)\s+([^.!\n]{8,400})",
        cleaned,
        re.I,
    )
    if on_match:
        chunk = on_match.group(1)
        parts = re.split(r",|\band\b", chunk)
        medications = [p.strip(" .;") for p in parts if len(p.strip()) > 2][:12]

    for line in cleaned.splitlines():
        line = line.strip(" .;")
        if not line:
            continue
        if _DEMOGRAPHIC_LINE.match(line):
            continue
        age_only = _BARE_AGE.match(line)
        if age_only:
            n = int(age_only.group(1))
            if 1 <= n <= 120:
                bare_ages.append(n)
            continue
        numbered = re.match(r"^(?:\d+[\.\)]\s*|[-*]\s*)(.+)$", line)
        candidate = numbered.group(1).strip() if numbered else line
        if _CASE_NARRATIVE.search(candidate) or len(candidate) > 100:
            continue
        if _DOSE_HINT.search(candidate) or (
            _MED_LINE.match(candidate)
            and len(candidate) >= 3
            and not re.search(r"[.?!]$", candidate)
            and candidate.lower() not in {"yes", "no", "none", "unknown", "skip"}
        ):
            if candidate not in medications:
                medications.append(candidate)

    if age is None and len(bare_ages) == 1:
        age = bare_ages[0]

    labs: dict[str, float] = {}
    for key, pattern in (
        ("egfr", r"\begfr\s*[:\-]?\s*(\d+(?:\.\d+)?)"),
        ("creatinine", r"\bcreatinine\s*[:\-]?\s*(\d+(?:\.\d+)?)"),
        ("potassium", r"\b(?:potassium|k\+)\s*[:\-]?\s*(\d+(?:\.\d+)?)"),
        ("inr", r"\binr\s*[:\-]?\s*(\d+(?:\.\d+)?)"),
    ):
        m = re.search(pattern, cleaned, re.I)
        if m:
            labs[key] = float(m.group(1))

    conditions: list[str] = []
    for token, label in (
        (r"\batrial fibrillation\b|\bafib\b|\baf\b", "Atrial fibrillation"),
        (r"\bdiabetes\b|\bt2dm\b", "Type 2 diabetes mellitus"),
        (r"\bhypertension\b|\bhtn\b", "Hypertension"),
        (r"\bckd\b|\bchronic kidney\b", "Chronic kidney disease"),
        (r"\bheart failure\b|\bhfr[ef]\b", "Heart failure"),
    ):
        if re.search(token, cleaned, re.I):
            conditions.append(label)

    return {
        "name": name,
        "age": age,
        "sex": sex,
        "medications": medications,
        "conditions": conditions,
        "allergies": [],
        "pregnant": None,
        "breastfeeding": None,
        "labs": labs,
        "weight_kg": None,
        "summary": "Extracted from free text (heuristic — confirm before running).",
        "extraction_method": "heuristic",
    }


def _merge_extracted_case(primary: dict, fallback: dict) -> dict:
    """Fill missing LLM fields from heuristic extraction."""
    merged = {**primary}
    for key in ("name", "age", "sex", "pregnant", "breastfeeding", "weight_kg"):
        if merged.get(key) in (None, "", []):
            value = fallback.get(key)
            if value not in (None, "", []):
                merged[key] = value
    for key in ("medications", "conditions", "allergies"):
        if not merged.get(key) and fallback.get(key):
            merged[key] = fallback[key]
    if not merged.get("labs") and fallback.get("labs"):
        merged["labs"] = fallback["labs"]
    return merged


def extract_case_from_text(text: str) -> dict:
    """LLM (or heuristic) extraction for conversational intake confirmation chips."""
    cleaned = (text or "").strip()
    if not cleaned:
        return {
            "name": None,
            "age": None,
            "sex": None,
            "medications": [],
            "conditions": [],
            "allergies": [],
            "pregnant": None,
            "breastfeeding": None,
            "labs": {},
            "weight_kg": None,
            "summary": "No case text provided.",
            "extraction_method": "empty",
            "llm_available": llm_available(),
        }

    if llm_available():
        raw = _chat(_EXTRACT_SYSTEM, cleaned[:8000], max_tokens=900)
        if raw:
            try:
                start = raw.find("{")
                end = raw.rfind("}")
                if start >= 0 and end > start:
                    data = json.loads(raw[start : end + 1])
                    if isinstance(data, dict):
                        data["extraction_method"] = "llm"
                        data["llm_available"] = True
                        data.setdefault("medications", [])
                        data.setdefault("conditions", [])
                        data.setdefault("allergies", [])
                        data.setdefault("labs", {})
                        heuristic = _heuristic_case_extract(cleaned)
                        return _merge_extracted_case(data, heuristic)
            except (json.JSONDecodeError, TypeError, ValueError):
                pass

    result = _heuristic_case_extract(cleaned)
    result["llm_available"] = llm_available()
    return result

