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
    "the medication-review context provided (findings, recommendations, data "
    "quality). Medications may be referred to by brand OR generic name — treat "
    "a brand name and its generic as the same drug (any terminology notes "
    "provided are authoritative), and answer directly about the drug without "
    "remarking that the brand name itself was not found. If the answer is "
    "genuinely not in the context, say so and suggest what data would be "
    "needed — do not guess. Audience: {audience}. "
    "Keep answers under 120 words. Never invent findings, drugs, or lab values."
)


def answer_question(question: str, context: dict, *, audience: str = "clinician") -> str | None:
    """Live Q&A over a completed review. Returns None when LLM is unavailable."""
    from backend.services.llm.brand_map import terminology_notes

    system = _ASSISTANT_SYSTEM.format(
        audience="a healthcare professional" if audience == "clinician" else "a patient (plain language, no jargon)"
    )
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
