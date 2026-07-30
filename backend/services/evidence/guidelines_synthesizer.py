from __future__ import annotations

import json
import os

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None

SYSTEM_PROMPT = (
    "You are a clinical pharmacist reviewing medication appropriateness. "
    "Assess ONLY using the provided guideline excerpts — do not use general knowledge. "
    "Be concise. Return ONLY valid JSON — no markdown, no explanation outside the JSON."
)


def build_prompt(medications: list, conditions: list, guideline_chunks: list) -> str:
    condition_str = ", ".join(conditions) if conditions else "None specified"

    med_lines = []
    for i, med in enumerate(medications, 1):
        name = med.get("generic_name") or med.get("raw_name", "unknown")
        med_lines.append(f"  {i}. {name}")

    excerpt_lines = []
    for i, chunk in enumerate(guideline_chunks[:5], 1):
        title = chunk.get("document_title", "Unknown")
        url = chunk.get("source_url", "")
        text = chunk.get("text", "")
        excerpt_lines.append(f"  [{i}] {title} ({url}): {text}")

    excerpts_str = "\n".join(excerpt_lines) if excerpt_lines else "  (none)"

    return (
        f"Patient conditions: {condition_str}\n\n"
        f"Medications:\n" + "\n".join(med_lines) + "\n\n"
        f"Guideline excerpts:\n{excerpts_str}\n\n"
        "Respond with a JSON object with exactly these three keys:\n"
        "  appropriateness_assessment: list of {medication, appropriate (bool), reason, source_url}\n"
        "  therapy_gaps: list of {missing_drug_class, reason, source_url}\n"
        "  combination_opportunities: list of {drugs (list), combination_product, reason}"
    )


def assess_with_groq(medications: list, conditions: list, guideline_chunks: list) -> dict:
    if not GROQ_API_KEY or not guideline_chunks or client is None:
        return {"skipped": True}

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(medications, conditions, guideline_chunks)},
        ],
        temperature=0.1,
        max_tokens=1500,
    )

    raw_text = response.choices[0].message.content
    # Strip markdown fences if the model wraps the JSON anyway
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```", 1)[1]   # drop opening fence
        cleaned = cleaned.rsplit("```", 1)[0]  # drop closing fence
        cleaned = cleaned.lstrip("json").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return {"error": "parse_failed", "raw": raw_text[:500]}


if __name__ == "__main__":
    from backend.services.evidence.guidelines_retriever import retrieve_guidelines

    chunks = retrieve_guidelines("lisinopril heart failure ACE inhibitor", top_k=5)
    meds = [
        {"generic_name": "lisinopril", "status": "found"},
        {"generic_name": "metoprolol", "status": "found"},
    ]
    conditions = ["Heart Failure"]
    result = assess_with_groq(meds, conditions, chunks)
    print(json.dumps(result, indent=2))
