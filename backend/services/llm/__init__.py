"""LLM layer — plain-language rephrasing over deterministic clinical output.

The clinical engines produce all findings and recommendations; the LLM only
explains, answers questions about, or polishes that content. Every function
degrades gracefully (returns None / {}) when GROQ_API_KEY is absent or the
call fails, so the product works fully offline.
"""

from backend.services.llm.clinical_llm import (
    answer_question,
    extract_case_from_text,
    generate_action_explanations,
    iter_answer_question,
    iter_polish_note,
    llm_available,
    polish_note,
)

__all__ = [
    "answer_question",
    "extract_case_from_text",
    "generate_action_explanations",
    "iter_answer_question",
    "iter_polish_note",
    "llm_available",
    "polish_note",
]
