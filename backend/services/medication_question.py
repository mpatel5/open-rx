"""Minimum-information medication Q&A (question-driven, not intake-driven)."""

from __future__ import annotations

import re
from typing import Any

from backend.services.adaptive.knowledge import load_medication_knowledge
from backend.services.adaptive.signals import extract_label_signals
from backend.services.evidence.dailymed import (
    dailymed_drug_info_url,
    normalize_dailymed_reference_url,
)
from backend.services.safety.allergies import _normalize

_REPRODUCTIVE_QUESTION_RE = re.compile(
    r"pregnan|pregnant|trimester|breastfeed|nursing|lactat|birth defect",
    re.IGNORECASE,
)


def _dose_excerpt(ingredient: str) -> dict[str, Any]:
    try:
        from backend.dose_rule_db import load_dose_documents

        return (load_dose_documents() or {}).get(_normalize(ingredient)) or {}
    except Exception:
        return {}


def _question_needs_reproductive_sources(question: str) -> bool:
    return bool(_REPRODUCTIVE_QUESTION_RE.search(str(question or "")))


def _collect_evidence_links(
    *,
    medication: str,
    ingredient: str,
    question: str,
    packet: dict[str, Any],
    doc: dict[str, Any],
) -> list[dict[str, str]]:
    """Patient-facing Source links for the answer (DailyMed + MotherToBaby when relevant)."""
    links: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(source: str, url: str | None) -> None:
        cleaned = str(url or "").strip()
        if not cleaned or not cleaned.lower().startswith("http"):
            return
        key = cleaned.lower()
        if key in seen:
            return
        seen.add(key)
        links.append({"source": source, "reference_url": cleaned})

    setid = packet.get("setid") or doc.get("setid")
    dailymed_url = (
        dailymed_drug_info_url(setid)
        or normalize_dailymed_reference_url(
            setid=setid,
            reference_url=packet.get("reference_url") or doc.get("reference_url"),
            ingredient=ingredient or medication,
        )
    )
    add("FDA DailyMed", dailymed_url)

    if _question_needs_reproductive_sources(question):
        try:
            from backend.services.evidence.mothertobaby import fetch_mothertobaby_record

            record = fetch_mothertobaby_record(ingredient or medication)
            if record:
                add(
                    "MotherToBaby",
                    record.get("reference_url") or record.get("database_url"),
                )
        except Exception:
            pass

    return links


def build_medication_question_context(
    *,
    medication: str,
    question: str,
    facts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build a slim LLM context for one medication question.

    Uses local DailyMed / dose-document labeling — not a full regimen review.
    """
    facts = facts or {}
    name = str(medication or "").strip()
    packets = load_medication_knowledge([name], fetch_remote=True)
    packet = packets[0] if packets else {}
    ingredient = packet.get("ingredient") or _normalize(name)
    doc = _dose_excerpt(ingredient or name)

    sections: dict[str, Any] = {}
    # Prefer sections already gathered on the knowledge packet path.
    try:
        from backend.services.safety.allergies import _get_label_sections_for_med

        med = {
            "raw_name": name,
            "generic_name": ingredient or name.lower(),
            "status": "found",
        }
        sections = _get_label_sections_for_med(
            med,
            dose_documents={(ingredient or name.lower()): doc},
        ) or {}
    except Exception:
        sections = {}

    dosing = doc.get("dosing_excerpt") or sections.get("dosing_excerpt") or ""
    signals = packet.get("signals") or extract_label_signals(sections, extra_text=dosing)

    label_bits: dict[str, str] = {}
    for key in (
        "indications",
        "dosage_and_administration",
        "contraindications",
        "warnings",
        "boxed_warning",
        "pregnancy",
        "lactation",
        "drug_interactions",
        "adverse_reactions",
    ):
        value = sections.get(key)
        if isinstance(value, list):
            text = " ".join(str(part) for part in value if part)
        else:
            text = str(value or "")
        if text.strip():
            label_bits[key] = text[:900]

    if dosing and "dosage_and_administration" not in label_bits:
        label_bits["dosage_and_administration"] = str(dosing)[:900]

    evidence = _collect_evidence_links(
        medication=name,
        ingredient=ingredient or name,
        question=question,
        packet=packet,
        doc=doc,
    )
    primary_url = (
        (evidence[0].get("reference_url") if evidence else None)
        or packet.get("reference_url")
        or doc.get("reference_url")
    )

    return {
        "mode": "medication_question",
        "principle": "minimum_information",
        "medication": name,
        "ingredient": ingredient,
        "question": str(question or "").strip(),
        "patient_facts": {
            key: value
            for key, value in (facts or {}).items()
            if value is not None and value != ""
        },
        "reference_url": primary_url,
        "setid": packet.get("setid") or doc.get("setid"),
        "evidence": evidence,
        "label_signals": {k: v for k, v in (signals or {}).items() if v},
        "label_excerpts": label_bits,
        "coverage_note": (
            "Answer only the patient's question using these label excerpts and facts. "
            "Do not invent a full medication review. If a needed fact is missing, say what "
            "would change the answer. Suggest discussing with a doctor or pharmacist for "
            "personal medical advice."
        ),
    }
