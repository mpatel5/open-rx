"""
Rank pregnancy warning excerpts by contraindication-style strength.

Used when choosing patient-facing finding copy among DailyMed, MotherToBaby,
and MedlinePlus, and when picking the strongest span within a single source.
"""

from __future__ import annotations

import re

from backend.services.reports.clinical_text import truncate_excerpt

# Higher = stronger patient-facing warning language.
_STRENGTH_PHRASES: tuple[tuple[str, int], ...] = (
    ("boxed warning", 100),
    ("contraindicated", 95),
    ("do not take if you are pregnant", 94),
    ("do not take if pregnant", 94),
    ("do not take", 72),  # boosted further when pregnancy cues co-occur
    ("may harm the fetus", 90),
    ("may cause fetal harm", 90),
    ("harm the fetus", 88),
    ("fetal toxicity", 88),
    ("embryofetal toxicity", 88),
    ("embryo-fetal toxicity", 88),
    ("fetal death", 92),
    ("discontinue when pregnancy is detected", 87),
    ("discontinue as soon as pregnancy is detected", 87),
    ("discontinue", 70),
    ("when pregnancy is detected", 82),
    ("should not be used during pregnancy", 85),
    ("do not use during pregnancy", 85),
    ("avoid use during pregnancy", 84),
    ("not recommended during pregnancy", 80),
    ("not recommended in pregnancy", 80),
    ("low levels of amniotic fluid", 86),
    ("amniotic fluid", 84),
    ("after the first trimester", 78),
    ("poor lung development", 82),
    ("kidney problems", 70),
    ("talk with your healthcare provider right away", 76),
    ("talk to your healthcare provider right away", 76),
    ("call your doctor immediately", 76),
    ("serious problems for the developing baby", 78),
    ("kernicterus", 75),
    ("teratogen", 75),
    ("birth defects", 55),
    ("miscarriage", 60),
)

# Subtracted when present — soft uncertainty / first-trimester FAQ openers.
_WEAKNESS_PHRASES: tuple[tuple[str, int], ...] = (
    ("it's not known", 48),
    ("it is not known", 48),
    ("not known if", 42),
    ("not known whether", 42),
    ("unknown whether", 38),
    ("does taking", 12),  # typical soft FAQ opener
    ("increase the chance of birth defects", 18),
    ("unlikely to increase", 35),
    ("does not appear to increase", 30),
)

# Tie-break when scores equal: MotherToBaby > DailyMed > MedlinePlus.
SOURCE_TIE_BREAK: dict[str, int] = {
    "mothertobaby": 0,
    "mtb": 0,
    "dailymed": 1,
    "fda dailymed": 1,
    "medlineplus": 2,
}


def pregnancy_copy_strength(text: str | None) -> int:
    """Score how strongly text warns against use in pregnancy (higher = stronger)."""
    lower = (text or "").lower()
    if not lower.strip():
        return 0
    strength = 0
    for phrase, score in _STRENGTH_PHRASES:
        if phrase in lower:
            strength = max(strength, score)
    # "Do not take <drug> if you are pregnant" (drug name may sit between tokens).
    if "do not take" in lower and "pregnant" in lower:
        strength = max(strength, 94)
    if "discontinue" in lower and "pregnancy" in lower:
        strength = max(strength, 87)
    weakness = 0
    for phrase, penalty in _WEAKNESS_PHRASES:
        if phrase in lower:
            weakness = max(weakness, penalty)
    # Soft-only FAQ answers (not known + birth defects) should score near zero.
    return max(0, strength - weakness)


def select_strongest_pregnancy_excerpt(
    text: str | None,
    *,
    max_length: int = 500,
) -> str:
    """
    Prefer a window containing the strongest warning phrases over the page opener.

    Falls back to a leading truncate when no strength signals are found.
    """
    full = re.sub(r"\s+", " ", (text or "").strip())
    if not full:
        return ""

    sentences = _split_sentences(full)
    if sentences:
        best_idx = max(
            range(len(sentences)),
            key=lambda i: (pregnancy_copy_strength(sentences[i]), len(sentences[i])),
        )
        # Prefer 1–2 sentence spans so ACEI amniotic warnings keep their lead-in.
        span_options: list[tuple[int, int, str]] = []
        for start, end in (
            (best_idx, best_idx),
            (max(0, best_idx - 1), best_idx),
            (best_idx, min(len(sentences) - 1, best_idx + 1)),
            (max(0, best_idx - 1), min(len(sentences) - 1, best_idx + 1)),
        ):
            span = " ".join(sentences[start : end + 1]).strip()
            if not span:
                continue
            # Prefer stronger copy, then earlier lead-in (amniotic / after-T1),
            # then length nearer a readable card excerpt.
            span_options.append((
                pregnancy_copy_strength(span),
                -start,  # earlier start wins ties
                -abs(len(span) - 320),
                span,
            ))
        span_options.sort(reverse=True)
        best_span = span_options[0][3]
        if pregnancy_copy_strength(best_span) > 0:
            return truncate_excerpt(best_span, max_length=max_length) or best_span

    if len(full) <= max_length:
        return full

    lower = full.lower()
    best_score = -1
    best_window = full[:max_length]
    for phrase, _score in _STRENGTH_PHRASES:
        idx = lower.find(phrase)
        while idx >= 0:
            start = max(0, idx - 60)
            period = full.rfind(". ", 0, idx)
            if period >= 0 and idx - period < 220:
                start = period + 2
            window = full[start : start + max_length]
            score = pregnancy_copy_strength(window)
            if score > best_score:
                best_score = score
                best_window = window
            idx = lower.find(phrase, idx + len(phrase))

    if best_score <= 0:
        return truncate_excerpt(full, max_length=max_length) or full[:max_length]

    return truncate_excerpt(best_window, max_length=max_length) or best_window


def pick_strongest_copy_candidate(
    candidates: list[dict],
) -> dict | None:
    """
    Choose the display-copy candidate with the highest strength score.

    Each candidate: {text, kind, ...}. Optional kind/source_key for tie-break.
    """
    scored: list[tuple[int, int, dict]] = []
    for item in candidates:
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        kind = str(item.get("kind") or item.get("source_key") or "").lower()
        tie = SOURCE_TIE_BREAK.get(kind, 9)
        scored.append((pregnancy_copy_strength(text), -tie, item))
    if not scored:
        return None
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return scored[0][2]


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [part.strip() for part in parts if part.strip()]
