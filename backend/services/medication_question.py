"""Minimum-information medication Q&A (question-driven, not intake-driven)."""

from __future__ import annotations

import re
from typing import Any

from backend.services.adaptive.knowledge import load_medication_knowledge
from backend.services.adaptive.signals import extract_label_signals
from backend.services.evidence.dailymed import (
    dailymed_drug_info_url,
    dailymed_section_label,
    dailymed_section_url,
    extract_fda_adverse_reaction_items,
    extract_setid_from_url,
    fetch_medication_qa_sections,
    fetch_spl_document_title,
    resolve_medication_ingredient,
    search_dailymed,
    truncate_qa_section_text,
)
from backend.services.clinical.allergy_detection import _normalize

_REPRODUCTIVE_QUESTION_RE = re.compile(
    r"pregnan|pregnant|trimester|breastfeed|nursing|lactat|birth defect|fertil",
    re.IGNORECASE,
)

# Question → preferred DailyMed SPL section keys (in priority order).
_QUESTION_SECTION_PREFERENCES: list[tuple[re.Pattern[str], list[str]]] = [
    (re.compile(r"pregnan|pregnant|trimester|fertil|birth defect", re.I), ["pregnancy", "use_in_specific_populations", "boxed_warning", "warnings"]),
    (re.compile(r"breastfeed|nursing|lactat", re.I), ["lactation", "use_in_specific_populations", "warnings"]),
    (
        re.compile(
            r"with food|without food|empty stomach|missed dose|crush|split|capsule|storage|travel|morning|night|how (do|should) i take|best time",
            re.I,
        ),
        [
            "patient_package_insert",
            "medication_guide",
            "information_for_patients",
            "dosage_and_administration",
            "how_supplied",
        ],
    ),
    (re.compile(r"what('?s| is) it for|prescribed|treat|indication|how does .+ work|starts working|how long", re.I), ["indications", "dosage_and_administration"]),
    (re.compile(r"ibuprofen|tylenol|acetaminophen|aspirin|alcohol|cbd|marijuana|caffeine|vitamin|supplement|herbal|vaccine|interaction|together|combine|with", re.I), ["drug_interactions", "warnings", "contraindications"]),
    (re.compile(r"side effect|adverse|warning sign|rash|nausea|dizzy|emergency|call my doctor|addictive", re.I), ["adverse_reactions", "warnings", "boxed_warning", "contraindications"]),
    (re.compile(r"blood work|lab(s)?|monitor|liver|kidney|creatinine|ast|alt", re.I), ["warnings", "laboratory_tests", "dosage_and_administration"]),
]


def _dose_excerpt(ingredient: str) -> dict[str, Any]:
    try:
        from backend.dose_rule_db import load_dose_documents

        return (load_dose_documents() or {}).get(_normalize(ingredient)) or {}
    except Exception:
        return {}


def _question_needs_reproductive_sources(
    question: str,
    question_id: str | None = None,
) -> bool:
    qid = str(question_id or "").strip().lower()
    if qid in {"pregnancy", "breastfeeding", "fertility"}:
        return True
    return bool(_REPRODUCTIVE_QUESTION_RE.search(str(question or "")))


def _preferred_sections_for_question(
    question: str,
    question_id: str | None = None,
) -> list[str]:
    qid = str(question_id or "").strip().lower()
    # Experiential side-effect flow: always prefer adverse / warnings label sections.
    if qid in {"experiencing_side_effect", "side_effects", "serious_warnings", "symptoms_monitor"}:
        return ["adverse_reactions", "warnings", "boxed_warning", "contraindications"]
    if qid == "pregnancy":
        return ["pregnancy", "use_in_specific_populations", "boxed_warning", "warnings", "contraindications"]
    if qid == "breastfeeding":
        return ["lactation", "pregnancy", "use_in_specific_populations", "warnings"]
    if qid == "fertility":
        return ["pregnancy", "warnings", "use_in_specific_populations"]
    q = str(question or "")
    for pattern, sections in _QUESTION_SECTION_PREFERENCES:
        if pattern.search(q):
            return list(sections)
    return ["warnings", "indications", "dosage_and_administration"]


def _resolve_setid(packet: dict[str, Any], doc: dict[str, Any]) -> str | None:
    for candidate in (
        packet.get("setid"),
        doc.get("setid"),
        extract_setid_from_url(packet.get("reference_url")),
        extract_setid_from_url(doc.get("reference_url")),
    ):
        cleaned = str(candidate or "").strip()
        if cleaned and not cleaned.startswith("fixture"):
            return cleaned
    return None


def _label_title(
    packet: dict[str, Any],
    doc: dict[str, Any],
    medication: str,
    setid: str | None = None,
) -> str:
    for candidate in (
        doc.get("title"),
        packet.get("title"),
        packet.get("label_title"),
        packet.get("product_name"),
    ):
        text = str(candidate or "").strip()
        if text and text.lower() != str(medication or "").strip().lower():
            return text
    if setid:
        spl_title = fetch_spl_document_title(setid)
        if spl_title:
            return spl_title
    ingredient = packet.get("ingredient") or medication
    return str(ingredient or medication).strip()


def _collect_evidence_links(
    *,
    medication: str,
    ingredient: str,
    question: str,
    packet: dict[str, Any],
    doc: dict[str, Any],
    label_excerpts: dict[str, str],
    question_id: str | None = None,
    label_gap: str | None = None,
    medlineplus_record: dict[str, Any] | None = None,
    medlineplus_administration: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Patient-facing Source links for the answer.

    DailyMed links identify the exact SPL label (setid + title) and the section
    used — not a generic drug search across multiple labels.
    """
    mp_record = medlineplus_record or medlineplus_administration
    if _is_food_administration_question(question, question_id=question_id):
        return _collect_food_evidence_links(
            medication=medication,
            ingredient=ingredient,
            question=question,
            packet=packet,
            doc=doc,
            label_excerpts=label_excerpts,
            question_id=question_id,
            label_gap=label_gap,
            medlineplus_administration=mp_record,
        )

    links: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(item: dict[str, Any]) -> None:
        cleaned = str(item.get("reference_url") or item.get("url") or "").strip()
        if not cleaned or not cleaned.lower().startswith("http"):
            return
        key = cleaned.lower()
        if key in seen:
            return
        seen.add(key)
        payload = {**item, "reference_url": cleaned}
        links.append(payload)

    setid = _resolve_setid(packet, doc)
    title = _label_title(packet, doc, medication, setid)
    preferred = _preferred_sections_for_question(question, question_id)
    topic_gap = label_gap or _infer_patient_topic_gap(question, question_id)

    if topic_gap:
        section_keys = _label_section_keys_for_gap(label_excerpts, preferred, topic_gap)
        if not section_keys:
            section_keys = [
                key for key in preferred
                if str(label_excerpts.get(key) or "").strip()
            ]
        has_label = bool(section_keys)
    else:
        section_keys = []
        for key in preferred:
            if str(label_excerpts.get(key) or "").strip() and key not in section_keys:
                section_keys.append(key)
        has_label = bool(section_keys)

    specific_setid = str(setid or "").strip()
    if has_label and specific_setid and not specific_setid.startswith("fixture"):
        for section_key in section_keys[:2]:
            section_name = dailymed_section_label(section_key) or section_key.replace("_", " ").title()
            url = dailymed_section_url(specific_setid, section_key)
            if not url:
                continue
            add({
                "source": "FDA DailyMed",
                "section": section_name,
                "document_title": title,
                "setid": specific_setid,
                "priority": "high",
                "reference_url": url,
            })

    if _question_needs_reproductive_sources(question, question_id):
        try:
            from backend.services.evidence.mothertobaby import resolve_mothertobaby_reference

            mtb = resolve_mothertobaby_reference(ingredient or medication)
            if mtb and mtb.get("reference_url"):
                add({
                    "source": "MotherToBaby",
                    "section": "Pregnancy / breastfeeding fact sheet",
                    "document_title": mtb.get("display_name") or ingredient or medication,
                    "priority": "high",
                    "reference_url": mtb["reference_url"],
                    "role": "co_source",
                })
        except Exception:
            pass

    # MedlinePlus — always include the patient drug page for medication follow-ups.
    mp = mp_record
    if not mp:
        try:
            from backend.services.evidence.medlineplus import fetch_medlineplus_drug

            mp = fetch_medlineplus_drug(ingredient or medication)
        except Exception:
            mp = None
    if mp and (mp.get("reference_url") or mp.get("database_url")):
        topic_gap = label_gap or _infer_patient_topic_gap(question, question_id)
        mp_excerpt = _medlineplus_patient_excerpt(mp, topic_gap or label_gap)
        add({
            "source": "MedlinePlus",
            "section": (
                "How to take this medicine"
                if mp_excerpt and (topic_gap or label_gap) == "with_food"
                else "Patient drug information"
            ),
            "document_title": mp.get("document_title") or mp.get("title") or ingredient or medication,
            "priority": "high" if mp_excerpt else "medium",
            "reference_url": mp.get("reference_url") or mp.get("database_url"),
            "role": "primary",
            "rxcui": mp.get("rxcui"),
        })

    # Full DailyMed label when a specific section grounded the answer.
    if has_label and specific_setid and not specific_setid.startswith("fixture") and section_keys:
        label_url = dailymed_drug_info_url(specific_setid)
        if label_url:
            add({
                "source": "FDA DailyMed",
                "section": "Full label",
                "document_title": title,
                "setid": specific_setid,
                "priority": "medium",
                "reference_url": label_url,
            })

    return links


def _collect_source_excerpts_for_medication_question(
    *,
    medication: str,
    ingredient: str,
    question: str,
    label_excerpts: dict[str, str],
    evidence: list[dict[str, Any]],
    reference_url: str | None,
    question_id: str | None = None,
    label_gap: str | None = None,
    medlineplus_record: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Equal-footing text excerpts for LLM answer grounding (any/all sources).

    DailyMed sections always eligible. MotherToBaby / MedlinePlus page excerpts
    are included for reproductive questions. All patient medication questions also
    consult MedlinePlus alongside FDA DailyMed. MedlinePlus Connect ASHP summary
    blurbs are never used for grounding.
    """
    from backend.services.ask_answer_grounding import (
        _add_excerpt,
        _truncate,
        question_topic,
    )

    buckets: dict[str, dict[str, Any]] = {}
    preferred = _preferred_sections_for_question(question, question_id)
    for key in preferred:
        text = label_excerpts.get(key)
        if text:
            _add_excerpt(
                buckets,
                family="FDA DailyMed",
                excerpt=_truncate(text, 700),
                url=reference_url,
                section=dailymed_section_label(key) or key.replace("_", " ").title(),
            )
            break
    if "FDA DailyMed" not in buckets:
        for key, text in label_excerpts.items():
            if text:
                _add_excerpt(
                    buckets,
                    family="FDA DailyMed",
                    excerpt=_truncate(text, 700),
                    url=reference_url,
                    section=dailymed_section_label(key) or key.replace("_", " ").title(),
                )
                break

    topic = question_topic(question)
    if topic == "reproductive":
        try:
            from backend.services.evidence.mothertobaby import resolve_mothertobaby_reference

            mtb = resolve_mothertobaby_reference(ingredient or medication)
            if mtb and mtb.get("reference_url"):
                excerpt = str(mtb.get("pregnancy_excerpt") or "").strip()
                _add_excerpt(
                    buckets,
                    family="MotherToBaby",
                    excerpt=excerpt or "MotherToBaby pregnancy fact sheet",
                    url=mtb["reference_url"],
                    section="Pregnancy / breastfeeding fact sheet",
                )
        except Exception:
            pass
        try:
            from backend.services.evidence.medlineplus import (
                enrich_medlineplus_pregnancy,
                fetch_medlineplus_drug,
            )

            mp = fetch_medlineplus_drug(ingredient or medication)
            if mp:
                mp = enrich_medlineplus_pregnancy(mp) or mp
                excerpt = mp.get("pregnancy_excerpt") or mp.get("pregnancy_summary") or ""
                if excerpt:
                    _add_excerpt(
                        buckets,
                        family="MedlinePlus",
                        excerpt=str(excerpt),
                        url=mp.get("reference_url") or mp.get("database_url"),
                        section="Patient drug information",
                    )
        except Exception:
            pass

    if _is_food_administration_question(question, question_id=question_id):
        mp = medlineplus_record or _fetch_medlineplus_for_question(
            ingredient,
            medication,
            question,
            question_id,
            label_gap,
        )
        if mp:
            excerpt = (
                mp.get("administration_excerpt")
                or mp.get("administration_summary")
                or ""
            )
            if excerpt:
                _add_excerpt(
                    buckets,
                    family="MedlinePlus",
                    excerpt=str(excerpt),
                    url=mp.get("reference_url") or mp.get("database_url"),
                    section="How to take this medicine",
                )
    elif medlineplus_record:
        excerpt = _medlineplus_patient_excerpt(
            medlineplus_record,
            label_gap,
            question_id=question_id,
        )
        if excerpt and "MedlinePlus" not in buckets:
            section = "Patient drug information"
            if str(question_id or "").strip() in {
                "experiencing_side_effect",
                "side_effects",
                "serious_warnings",
                "symptoms_monitor",
            }:
                section = "Side effects"
            _add_excerpt(
                buckets,
                family="MedlinePlus",
                excerpt=str(excerpt),
                url=medlineplus_record.get("reference_url") or medlineplus_record.get("database_url"),
                section=section,
            )

    # Prefer excerpts already attached on evidence rows (e.g. tests / fixtures).
    for item in evidence or []:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "")
        family = None
        lower = source.lower()
        if "mothertobaby" in lower:
            family = "MotherToBaby"
        elif "medlineplus" in lower:
            family = "MedlinePlus"
        elif "dailymed" in lower or "fda" in lower:
            family = "FDA DailyMed"
        if not family:
            continue
        excerpt = item.get("evidence_excerpt") or item.get("excerpt") or ""
        if family == "MedlinePlus" and excerpt:
            pass
        if excerpt:
            _add_excerpt(
                buckets,
                family=family,
                excerpt=str(excerpt),
                url=item.get("reference_url") or item.get("url"),
                section=item.get("section"),
            )

    order = {"FDA DailyMed": 0, "MotherToBaby": 1, "MedlinePlus": 2}
    items = [item for item in buckets.values() if str(item.get("excerpt") or "").strip()]
    items.sort(key=lambda item: order.get(str(item.get("source")), 9))
    return items


# When the FDA label is silent on a patient question topic, answer with:
#   1) honest label-gap statement
#   2) optional "Generally, ..." counseling (only when safe/standard)
#   3) consult doctor/pharmacist
#
# If `general_guidance` is None, we only state the gap + consult — no invented clinical advice.
_LABEL_GAP_SPECS: dict[str, dict[str, Any]] = {
    "missed_dose": {
        "topic": "missed doses",
        "question_ids": {"missed_dose", "forgot_today"},
        "question_patterns": (
            re.compile(r"miss(?:ed)?(?: a)? dose", re.I),
            re.compile(r"forgot.*dose", re.I),
            re.compile(r"forgot(?:ten)? to take", re.I),
            re.compile(r"skip(?:ped)?(?: my| today's)? dose", re.I),
        ),
        "label_patterns": (
            re.compile(r"\bmiss(ed|ing)?\b", re.I),
            re.compile(r"\bforgot", re.I),
            re.compile(r"\bskip(ped)?\b", re.I),
            re.compile(r"make\s*up", re.I),
            re.compile(r"extra\s+dose", re.I),
            re.compile(r"\bdoubl(e|ing)\b", re.I),
        ),
        "sections": (
            "patient_package_insert",
            "medication_guide",
            "information_for_patients",
            "dosage_and_administration",
            "overdosage",
            "warnings",
        ),
        "general_guidance": (
            "if you miss a dose of {med}, take it as soon as you remember. "
            "However, if it's almost time for your next dose, skip the missed dose and "
            "continue with your regular dosing schedule. Do not take extra doses to make "
            "up for the missed one."
        ),
        "consult": "Consult your doctor or pharmacist for personalized advice on managing missed doses.",
    },
    "overdosage": {
        "topic": "taking too much / overdose",
        "question_ids": {"took_too_much"},
        "question_patterns": (
            re.compile(r"took too much", re.I),
            re.compile(r"overdose", re.I),
            re.compile(r"too many (dose|pill|tablet)", re.I),
        ),
        "label_patterns": (
            re.compile(r"\boverdos", re.I),
            re.compile(r"too much", re.I),
            re.compile(r"toxic dose", re.I),
        ),
        "sections": (
            "overdosage",
            "patient_package_insert",
            "medication_guide",
            "dosage_and_administration",
            "warnings",
        ),
        "general_guidance": None,
        "consult": (
            "If you think you took too much, contact Poison Control (1-800-222-1222 in the U.S.) "
            "or seek emergency care right away. Your doctor or pharmacist can also advise you."
        ),
    },
    "with_food": {
        "topic": "taking this medicine with or without food",
        "question_ids": {"with_food"},
        "question_patterns": (
            re.compile(r"with (or without )?food", re.I),
            re.compile(r"empty stomach", re.I),
            re.compile(r"before meals|after meals|with meals", re.I),
        ),
        "label_patterns": (
            re.compile(r"\bfood\b", re.I),
            re.compile(r"\bmeal", re.I),
            re.compile(r"empty stomach", re.I),
            re.compile(r"with food|without food", re.I),
        ),
        "sections": (
            "patient_package_insert",
            "medication_guide",
            "information_for_patients",
            "dosage_and_administration",
            "warnings",
        ),
        "general_guidance": (
            "if the label does not say otherwise, many medicines can be taken with or without food. "
            "Taking a dose with a small snack can help if the medicine upsets your stomach."
        ),
        "consult": "Ask your pharmacist whether food changes how well {med} works for you.",
    },
    "crush_split": {
        "topic": "crushing or splitting tablets",
        "question_ids": {"crush_split"},
        "question_patterns": (
            re.compile(r"crush", re.I),
            re.compile(r"split", re.I),
            re.compile(r"cut (the )?tablet", re.I),
        ),
        "label_patterns": (
            re.compile(r"\bcrush", re.I),
            re.compile(r"\bsplit", re.I),
            re.compile(r"(?<!un)scored\b", re.I),
            re.compile(r"do not crush|do not chew|do not break", re.I),
            re.compile(r"extended.?release|sustained.?release|enteric", re.I),
        ),
        "sections": (
            "patient_package_insert",
            "medication_guide",
            "dosage_and_administration",
            "how_supplied",
            "warnings",
        ),
        "general_guidance": (
            "do not crush, chew, or split tablets unless the label or your pharmacist says it is okay. "
            "Extended-release, enteric-coated, and some capsules can release too much medicine at once if altered."
        ),
        "consult": "Ask your pharmacist before crushing or splitting {med}.",
    },
    "open_capsule": {
        "topic": "opening capsules",
        "question_ids": {"open_capsule"},
        "question_patterns": (
            re.compile(r"open(ing)? the capsule", re.I),
            re.compile(r"open.*capsule", re.I),
            re.compile(r"sprinkle", re.I),
        ),
        "label_patterns": (
            re.compile(r"open(ing)? (the )?capsule", re.I),
            re.compile(r"\bsprinkle\b", re.I),
            re.compile(r"do not open", re.I),
            re.compile(r"contents of the capsule", re.I),
        ),
        "sections": (
            "patient_package_insert",
            "medication_guide",
            "dosage_and_administration",
            "how_supplied",
            "warnings",
        ),
        "general_guidance": (
            "do not open capsules unless the label specifically allows it. "
            "Opening the wrong capsule can change how the medicine is absorbed or make it less safe."
        ),
        "consult": "Ask your pharmacist whether {med} capsules can be opened.",
    },
    "storage": {
        "topic": "storage",
        "question_ids": {"storage"},
        "question_patterns": (
            re.compile(r"\bstor(e|age)\b", re.I),
            re.compile(r"keep (it )?in", re.I),
            re.compile(r"where (should|do) i (keep|store)", re.I),
            re.compile(r"how (do|should) i (keep|store)", re.I),
            re.compile(r"room temperature|refrigerat", re.I),
        ),
        "label_patterns": (
            re.compile(r"\bstor(e|age)\b", re.I),
            re.compile(r"room temperature", re.I),
            re.compile(r"refrigerat", re.I),
            re.compile(r"protect from (light|moisture)", re.I),
            re.compile(r"controlled room", re.I),
        ),
        "sections": (
            "how_supplied",
            "patient_package_insert",
            "medication_guide",
            "dosage_and_administration",
        ),
        "general_guidance": (
            "store most tablets and capsules at room temperature, away from excess heat, moisture, "
            "and direct light, and keep them out of reach of children. Do not store medicine in a bathroom "
            "cabinet if it gets hot or humid."
        ),
        "consult": "Ask your pharmacist if you have questions about how to store {med}.",
        "gap_consult": (
            "Confirm storage instructions for {med} with your pharmacist, "
            "especially if it needs refrigeration."
        ),
    },
    "travel": {
        "topic": "traveling with this medication",
        "question_ids": {"travel"},
        "question_patterns": (
            re.compile(r"\btravel", re.I),
            re.compile(r"airport|flying|flight", re.I),
            re.compile(r"vacation|trip\b", re.I),
        ),
        "label_patterns": (
            re.compile(r"\btravel", re.I),
            re.compile(r"airport", re.I),
        ),
        "sections": (
            "patient_package_insert",
            "medication_guide",
            "how_supplied",
            "dosage_and_administration",
            "warnings",
        ),
        "general_guidance": (
            "keep your medicine in the original labeled container in your carry-on bag, "
            "bring enough for the whole trip plus a few extra days, and keep dosing times "
            "as close as possible to your usual schedule when time zones change."
        ),
        "consult": "Ask your pharmacist for travel tips specific to {med} if you need help planning doses across time zones.",
    },
    "timing": {
        "topic": "the best time of day to take this medication",
        "question_ids": {"best_time", "morning_night"},
        "question_patterns": (
            re.compile(r"best time", re.I),
            re.compile(r"morning or night", re.I),
            re.compile(r"time of day", re.I),
            re.compile(r"\bmorning\b.*\bnight\b|\bnight\b.*\bmorning\b", re.I),
        ),
        "label_patterns": (
            re.compile(r"\bmorning\b", re.I),
            re.compile(r"\bnight(time)?\b|bedtime|at bedtime", re.I),
            re.compile(r"same time (each|every) day", re.I),
            re.compile(r"with breakfast|with dinner|with lunch|at bedtime", re.I),
        ),
        "sections": (
            "patient_package_insert",
            "medication_guide",
            "information_for_patients",
            "dosage_and_administration",
        ),
        "general_guidance": (
            "take {med} at the same times each day when possible. "
            "If the label lists how often to take it (for example once daily or four times daily) "
            "but not morning vs night, choose times that fit your schedule and help you remember."
        ),
        "consult": "Ask your pharmacist for the best schedule for {med} based on your other medicines and routine.",
    },
}


_GAP_PATIENT_SECTIONS: dict[str, str] = {
    "missed_dose": "Missed Dose",
    "overdosage": "Overdose",
    "with_food": "Food and Administration",
    "crush_split": "Crushing or Splitting",
    "open_capsule": "Opening Capsules",
    "storage": "Storage",
    "travel": "Travel",
    "timing": "Timing",
}


def _patient_section_for_gap(gap_id: str) -> str:
    return _GAP_PATIENT_SECTIONS.get(gap_id, gap_id.replace("_", " ").title())


def _approved_patient_sources_checked(
    *,
    label_excerpts: dict[str, str],
    medlineplus_record: dict[str, Any] | None,
) -> list[str]:
    checked: list[str] = []
    if any(str(value or "").strip() for value in label_excerpts.values()):
        checked.append("FDA DailyMed")
    if isinstance(medlineplus_record, dict) and medlineplus_record.get("found", True):
        checked.append("MedlinePlus")
    return checked


def _medlineplus_answer_metadata(
    medication: str,
    gap_id: str,
    record: dict[str, Any],
) -> dict[str, Any]:
    return {
        "source": "MedlinePlus",
        "topic": str(medication or "").strip(),
        "section": _patient_section_for_gap(gap_id),
        "retrieved_at": record.get("topic_retrieved_at"),
        "source_url": record.get("topic_source_url") or record.get("reference_url"),
        "cache_status": record.get("topic_cache_status"),
    }


def _label_answer_metadata(
    medication: str,
    label_title: str,
    gap_id: str,
    *,
    reference_url: str | None = None,
) -> dict[str, Any]:
    return {
        "source": "FDA DailyMed",
        "topic": str(medication or "").strip(),
        "section": _patient_section_for_gap(gap_id),
        "retrieved_at": None,
        "source_url": reference_url,
        "cache_status": None,
        "document_title": str(label_title or medication or "").strip() or None,
    }


def _apply_answer_result(context: dict[str, Any], result: dict[str, Any] | str | None) -> str | None:
    if result is None:
        return None
    if isinstance(result, str):
        return result
    context["answer_metadata"] = list(result.get("metadata") or [])
    context["sources_checked"] = list(result.get("sources_checked") or [])
    context["guidance_type"] = result.get("guidance_type")
    return str(result.get("text") or "").strip() or None


# MedlinePlus page patterns for suggested follow-up question ids that are not label gaps.
_QUESTION_ID_MEDLINEPLUS_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "why_prescribed": (
        re.compile(r"prescribed|used for|used to treat", re.I),
        re.compile(r"condition|disease", re.I),
    ),
    "what_treats": (
        re.compile(r"used to treat|treats|condition", re.I),
    ),
    "how_works": (
        re.compile(r"works by|belongs to a class|mechanism", re.I),
    ),
    "when_starts": (
        re.compile(r"begins? to|improve|few (days|weeks)|starts working", re.I),
    ),
    "how_long_take": (
        re.compile(r"how long|continue taking|course of treatment", re.I),
    ),
    "if_stop": (
        re.compile(r"stop taking|do not stop|withdraw|suddenly", re.I),
    ),
    "can_stop": (
        re.compile(r"stop taking|do not stop|withdraw|suddenly", re.I),
    ),
    "side_effects": (
        re.compile(r"side effect", re.I),
        re.compile(r"may cause", re.I),
    ),
    "serious_warnings": (
        re.compile(r"call your doctor|emergency|serious|warning", re.I),
    ),
    "symptoms_monitor": (
        re.compile(r"monitor|watch for|symptom", re.I),
    ),
    "experiencing_side_effect": (
        re.compile(r"side effect|may cause|call your doctor", re.I),
    ),
    "with_rx": (
        re.compile(r"should not take|do not take|together with|interaction", re.I),
    ),
    "with_tylenol": (
        re.compile(r"acetaminophen|tylenol|should not take|together", re.I),
    ),
    "with_ibuprofen": (
        re.compile(r"ibuprofen|should not take|together", re.I),
    ),
    "with_aspirin": (
        re.compile(r"aspirin|should not take|together", re.I),
    ),
    "with_alcohol": (
        re.compile(r"alcohol|drink|beer|wine", re.I),
    ),
    "with_food_interaction": (
        re.compile(r"food|grapefruit|diet|avoid", re.I),
    ),
    "with_caffeine": (
        re.compile(r"caffeine|coffee|cola", re.I),
    ),
    "labs_needed": (
        re.compile(r"blood test|lab|monitor", re.I),
    ),
    "labs_how_often": (
        re.compile(r"how often|blood test|lab", re.I),
    ),
    "how_know_working": (
        re.compile(r"how (do|will) (i|you) know|improve|working", re.I),
    ),
    "pregnancy": (
        re.compile(r"pregnan|fetus|birth defect", re.I),
    ),
    "breastfeeding": (
        re.compile(r"breastfeed|nursing|lactat", re.I),
    ),
    "fertility": (
        re.compile(r"fertil|pregnan", re.I),
    ),
}


def _label_text_for_sections(label_excerpts: dict[str, str], section_keys: tuple[str, ...]) -> str:
    parts = [str(label_excerpts.get(key) or "").strip() for key in section_keys]
    return " ".join(part for part in parts if part)


def _preferred_label_sections_for_question(
    question: str,
    question_id: str | None = None,
) -> set[str]:
    preferred: set[str] = set()
    qid = str(question_id or "").strip()
    if qid == "experiencing_side_effect":
        preferred.update(
            ("adverse_reactions", "warnings", "boxed_warning", "patient_package_insert", "medication_guide")
        )
    q = str(question or "")
    for pattern, keys in _QUESTION_SECTION_PREFERENCES:
        if pattern.search(q):
            preferred.update(keys)
    return preferred


def _build_label_excerpts_for_llm(
    sections: dict[str, Any],
    *,
    question: str,
    question_id: str | None = None,
) -> dict[str, str]:
    """Trim full parsed SPL sections to question-focused excerpts for the LLM."""
    preferred = _preferred_label_sections_for_question(question, question_id)
    symptom_terms: list[str] = []
    if str(question_id or "").strip() == "experiencing_side_effect":
        symptom_terms = _experiencing_symptom_terms(question)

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
        "how_supplied",
        "overdosage",
        "information_for_patients",
        "patient_package_insert",
        "medication_guide",
    ):
        value = sections.get(key)
        if isinstance(value, list):
            text = " ".join(str(part) for part in value if part)
        else:
            text = str(value or "")
        if not text.strip():
            continue
        max_chars = 3500 if key in preferred else 1200
        keep = (
            symptom_terms
            if symptom_terms and key in ("adverse_reactions", "warnings")
            else None
        )
        label_bits[key] = truncate_qa_section_text(text, max_chars, keep_terms=keep)
    return label_bits


def _medlineplus_patterns_for_question(
    question: str,
    question_id: str | None,
    label_gap: str | None,
) -> tuple[re.Pattern[str], ...]:
    gap_id = str(label_gap or "").strip()
    if gap_id and gap_id in _LABEL_GAP_SPECS:
        return tuple(_LABEL_GAP_SPECS[gap_id]["label_patterns"])

    qid = str(question_id or "").strip()
    if qid in _QUESTION_ID_MEDLINEPLUS_PATTERNS:
        return _QUESTION_ID_MEDLINEPLUS_PATTERNS[qid]

    for spec in _LABEL_GAP_SPECS.values():
        if qid in spec.get("question_ids", set()):
            return tuple(spec["label_patterns"])

    q = str(question or "")
    for spec in _LABEL_GAP_SPECS.values():
        if any(pattern.search(q) for pattern in spec["question_patterns"]):
            return tuple(spec["label_patterns"])
    return ()


def _medlineplus_patient_excerpt(
    record: dict[str, Any] | None,
    label_gap: str | None = None,
    *,
    question_id: str | None = None,
) -> str:
    if not isinstance(record, dict):
        return ""
    if str(label_gap or "") == "with_food":
        return _medlineplus_administration_excerpt(record)
    qid = str(question_id or "").strip()
    if qid in {"experiencing_side_effect", "side_effects", "serious_warnings", "symptoms_monitor"}:
        summary = str(record.get("side_effects_summary") or "").strip()
        excerpt = str(record.get("side_effects_excerpt") or "").strip()
        if qid in _SIDE_EFFECT_OVERVIEW_QUESTION_IDS:
            if summary:
                return summary if not excerpt else f"{summary} {excerpt}".strip()
            return excerpt
        return str(
            record.get("side_effects_excerpt")
            or record.get("side_effects_summary")
            or record.get("topic_excerpt")
            or record.get("topic_summary")
            or ""
        ).strip()
    return str(
        record.get("topic_excerpt")
        or record.get("administration_excerpt")
        or record.get("pregnancy_excerpt")
        or record.get("topic_summary")
        or record.get("administration_summary")
        or record.get("pregnancy_summary")
        or ""
    ).strip()


def _fetch_medlineplus_for_question(
    ingredient: str,
    medication: str,
    question: str,
    question_id: str | None,
    label_gap: str | None,
) -> dict[str, Any] | None:
    try:
        from backend.services.evidence.medlineplus import (
            enrich_medlineplus_administration,
            enrich_medlineplus_pregnancy,
            enrich_medlineplus_topic,
            fetch_medlineplus_drug,
        )

        record = fetch_medlineplus_drug(ingredient or medication)
        if not record:
            return None
        if _question_needs_reproductive_sources(question, question_id):
            return enrich_medlineplus_pregnancy(record) or record
        if _is_food_administration_question(question, question_id=question_id):
            return enrich_medlineplus_administration(record) or record
        if str(question_id or "").strip() in {
            "experiencing_side_effect",
            "side_effects",
            "serious_warnings",
            "symptoms_monitor",
        }:
            from backend.services.evidence.medlineplus import enrich_medlineplus_side_effects

            return enrich_medlineplus_side_effects(record) or record
        patterns = _medlineplus_patterns_for_question(question, question_id, label_gap)
        if patterns:
            suffix = str(label_gap or question_id or "general")
            return enrich_medlineplus_topic(
                record,
                patterns=patterns,
                cache_suffix=suffix,
            ) or record
        return record
    except Exception:
        return None


def _sentences_matching_patterns(
    text: str,
    patterns: tuple[re.Pattern[str], ...],
) -> list[str]:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned or not patterns:
        return []
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    hits: list[str] = []
    for sentence in sentences:
        block = sentence.strip()
        if not block:
            continue
        if not any(pattern.search(block) for pattern in patterns):
            continue
        if block not in hits:
            hits.append(block)
    return hits


def _gap_label_sentences(label_excerpts: dict[str, str], gap_id: str) -> list[str]:
    spec = _LABEL_GAP_SPECS.get(gap_id)
    if not spec:
        return []
    return _sentences_matching_patterns(
        _label_text_for_sections(label_excerpts, spec["sections"]),
        tuple(spec["label_patterns"]),
    )


def _gap_medlineplus_sentences(
    record: dict[str, Any] | None,
    gap_id: str,
) -> list[str]:
    if gap_id == "with_food":
        return _medlineplus_food_sentences(record)
    spec = _LABEL_GAP_SPECS.get(gap_id)
    if not spec:
        return []
    return _sentences_matching_patterns(
        _medlineplus_patient_excerpt(record, gap_id),
        tuple(spec["label_patterns"]),
    )


def _food_sentence_rank(sentence: str) -> int:
    lower = str(sentence or "").lower()
    if re.search(r"take .+ with (food|milk)", lower):
        return 4
    if re.search(r"without food|empty stomach", lower):
        return 3
    if re.search(r"with food|with meals", lower):
        return 2
    if "food" in lower or "meal" in lower:
        return 1
    return 0


def _pick_helpful_food_lead(
    label_sentences: list[str],
    mp_sentences: list[str],
) -> tuple[str | None, str | None]:
    """Pick the clearest food-timing sentence and which source(s) it came from."""
    label_lead = _pick_food_lead_sentence(label_sentences) if label_sentences else None
    mp_lead = _pick_food_lead_sentence(mp_sentences) if mp_sentences else None
    if not label_lead:
        return mp_lead, "medlineplus" if mp_lead else None
    if not mp_lead:
        return label_lead, "label"
    if label_lead.strip().lower() == mp_lead.strip().lower():
        return label_lead, "both"
    label_rank = _food_sentence_rank(label_lead)
    mp_rank = _food_sentence_rank(mp_lead)
    if mp_rank > label_rank:
        return mp_lead, "medlineplus"
    if label_rank > mp_rank:
        return label_lead, "label"
    return mp_lead, "medlineplus"


def _infer_patient_topic_gap(
    question: str,
    question_id: str | None = None,
) -> str | None:
    """Map a patient medication question to a label-gap topic when possible."""
    qid = str(question_id or "").strip()
    for gap_id, spec in _LABEL_GAP_SPECS.items():
        if qid in spec.get("question_ids", set()):
            return gap_id
    q = str(question or "")
    for gap_id, spec in _LABEL_GAP_SPECS.items():
        if any(pattern.search(q) for pattern in spec["question_patterns"]):
            return gap_id
    return None


def _gap_sentence_rank(gap_id: str, sentence: str) -> int:
    if gap_id == "with_food":
        return _food_sentence_rank(sentence)
    lower = str(sentence or "").lower()
    rank = 0
    if re.search(
        r"\btake\b|\bdo not\b|\bdon't\b|\bavoid\b|\bstore\b|\bkeep\b|"
        r"\bcrush\b|\bsplit\b|\bmiss\b|\bforgot\b|\bif you\b",
        lower,
    ):
        rank += 3
    if re.search(r"\bas soon as\b|\bremember\b|\btemperature\b|\bwith food\b", lower):
        rank += 2
    if re.search(r"may cause|side effect|your doctor may instruct", lower):
        rank -= 3
    if lower.startswith("what ") or "should i follow" in lower:
        rank -= 4
    return rank


def _pick_helpful_gap_lead(
    gap_id: str,
    label_sentences: list[str],
    mp_sentences: list[str],
) -> tuple[str | None, str | None]:
    """Pick one actionable sentence; when sources disagree, prefer the more helpful."""
    if gap_id == "with_food":
        return _pick_helpful_food_lead(label_sentences, mp_sentences)

    def _best(sentences: list[str]) -> str | None:
        if not sentences:
            return None
        return max(sentences, key=lambda sentence: _gap_sentence_rank(gap_id, sentence))

    label_lead = _best(label_sentences)
    mp_lead = _best(mp_sentences)
    if not label_lead:
        return mp_lead, "medlineplus" if mp_lead else None
    if not mp_lead:
        return label_lead, "label"
    if label_lead.strip().lower() == mp_lead.strip().lower():
        return label_lead, "both"
    label_rank = _gap_sentence_rank(gap_id, label_lead)
    mp_rank = _gap_sentence_rank(gap_id, mp_lead)
    if mp_rank >= label_rank:
        return mp_lead, "medlineplus"
    return label_lead, "label"


def _sentence_for_attribution(sentence: str) -> str:
    """Lowercase a sourced sentence when it follows an attribution clause."""
    text = str(sentence or "").strip()
    if not text:
        return text
    return text[0].lower() + text[1:] if len(text) > 1 else text.lower()


_ORGAN_SYSTEM_PREFIX_RE = re.compile(
    r"^(?:Gastrointestinal|Cardiovascular|Central [Nn]ervous|Nervous [Ss]ystem|"
    r"Respiratory|Musculoskeletal|Dermatologic|Psychiatric|Renal|Hepatic|"
    r"Genitourinary|Metabolic|Ocular|Hemopoietic|Metabolism and Endocrine)\s+",
    re.I,
)


_BROAD_SIDE_EFFECT_SUMMARY_RE = re.compile(
    r"tell your doctor if any of these symptoms|some side effects can be serious",
    re.I,
)


def _is_broad_side_effect_summary(sentence: str) -> bool:
    text = str(sentence or "").strip()
    if not text:
        return True
    if len(text) > 180:
        return True
    return bool(_BROAD_SIDE_EFFECT_SUMMARY_RE.search(text))


def _matched_symptom_in_adverse_clause(
    text: str,
    patterns: tuple[re.Pattern[str], ...],
) -> str | None:
    """Extract the patient's symptom term from a label adverse-reaction clause."""
    block = _ORGAN_SYSTEM_PREFIX_RE.sub("", str(text or "").strip())
    for pattern in patterns:
        match = pattern.search(block)
        if match:
            return match.group(0).lower()
    return None


def _experiencing_medlineplus_lead(
    *,
    medication: str,
    mp_items: list[str],
    terms: list[str],
) -> str:
    med = str(medication or "this medication").strip() or "this medication"
    if not mp_items:
        return ""

    if len(mp_items) == 1:
        listed = f"{mp_items[0].lower()} is listed among the common side effects described for {med}"
    else:
        joined = ", ".join(item.lower() for item in mp_items[:-1])
        listed = (
            f"{joined} and {mp_items[-1].lower()} are listed among the "
            f"common side effects described for {med}"
        )

    unmatched = _unmatched_symptom_terms(terms, mp_items)
    if unmatched:
        if len(unmatched) == 1:
            return (
                f"{listed}. {unmatched[0].capitalize()} is not listed among the common or "
                f"serious side effects described for {med}."
            )
        joined = ", ".join(term.lower() for term in unmatched[:-1])
        return (
            f"{listed}. {joined.capitalize()} and {unmatched[-1].lower()} are not listed among "
            f"the common or serious side effects described for {med}."
        )
    return f"{listed}."


def _experiencing_fda_lead(
    *,
    symptom_phrase: str,
    fda_items: list[str],
    label_sentences: list[str],
    patterns: tuple[re.Pattern[str], ...],
) -> str:
    if fda_items:
        return f"{fda_items[0].lower()} is listed among the reported adverse reactions."

    for sentence in label_sentences:
        snippet = _matched_symptom_in_adverse_clause(sentence, patterns)
        if snippet:
            return f"{snippet} is listed among the reported adverse reactions."

    if label_sentences:
        block = label_sentences[0].strip()
        if len(block) > 120:
            for pattern in patterns:
                match = pattern.search(block)
                if match:
                    return (
                        f"{match.group(0).lower()} is listed among the "
                        f"reported adverse reactions."
                    )
        return _sentence_for_attribution(block)

    return (
        f"{symptom_phrase.lower()} is listed among the reported adverse reactions."
    )


def _answered_consult_line(gap_id: str, med: str, spec: dict[str, Any]) -> str:
    """Short closing line when FDA and/or MedlinePlus already answered the question."""
    if gap_id == "with_food":
        return (
            "Ask your doctor or pharmacist if you have questions about diet changes while taking "
            f"{med}."
        )
    if gap_id == "storage":
        return f"Ask your pharmacist if you have questions about how to store {med}."
    return str(spec.get("consult") or (
        "Consult your doctor or pharmacist for personalized advice."
    )).format(med=med)


def _format_dual_source_patient_answer(
    *,
    gap_id: str,
    medication: str,
    label_title: str,
    label_excerpts: dict[str, str],
    medlineplus_record: dict[str, Any] | None = None,
    label_gap: str | None = None,
    sources_checked: list[str] | None = None,
    reference_url: str | None = None,
) -> dict[str, Any] | None:
    """One concise patient answer after checking FDA label and MedlinePlus."""
    spec = _LABEL_GAP_SPECS.get(gap_id)
    if not spec:
        return None

    label_sentences = _gap_label_sentences(label_excerpts, gap_id)
    mp_sentences = _gap_medlineplus_sentences(medlineplus_record, gap_id)
    if not label_sentences and not mp_sentences:
        return None

    med = str(medication or "this medication").strip() or "this medication"
    title = str(label_title or med).strip() or med
    lead, source = _pick_helpful_gap_lead(gap_id, label_sentences, mp_sentences)
    if not lead:
        return None
    lead_text = _sentence_for_attribution(lead)

    lines: list[str] = []
    if source == "both":
        lines.append(f"According to the FDA label and MedlinePlus, {lead_text}")
    elif source == "label":
        lines.append(f"According to the FDA label for {title}, {lead_text}")
    else:
        lines.append(f"According to MedlinePlus, {lead_text}")

    if gap_id == "with_food":
        dietary = _pick_dietary_sentence(
            label_sentences + mp_sentences,
            exclude=[lead],
        )
        if dietary and dietary not in lines:
            lines.append(dietary)

    if gap_id == "missed_dose":
        if source == "label":
            extra_pool = label_sentences
        elif source == "medlineplus":
            extra_pool = mp_sentences
        else:
            extra_pool = list(dict.fromkeys(label_sentences + mp_sentences))
        for sentence in extra_pool:
            if sentence.strip().lower() == lead.strip().lower():
                continue
            if sentence not in lines:
                lines.append(sentence)

    metadata: list[dict[str, Any]] = []
    if source in {"label", "both"}:
        metadata.append(_label_answer_metadata(
            med,
            title,
            gap_id,
            reference_url=reference_url,
        ))
    if source in {"medlineplus", "both"} and isinstance(medlineplus_record, dict):
        metadata.append(_medlineplus_answer_metadata(med, gap_id, medlineplus_record))

    if (
        source == "medlineplus"
        and str(label_gap or "").strip() == gap_id
    ):
        lines.append("")
        lines.append(
            f"Note: The FDA prescription label for {title} does not include "
            f"separate {_patient_section_for_gap(gap_id).lower()} instructions."
        )

    lines.append("")
    lines.append(_answered_consult_line(gap_id, med, spec))
    return {
        "text": "\n".join(lines),
        "metadata": metadata,
        "sources_checked": sources_checked or _approved_patient_sources_checked(
            label_excerpts=label_excerpts,
            medlineplus_record=medlineplus_record,
        ),
        "guidance_type": "sourced",
    }


def format_dual_source_gap_answer(
    *,
    gap_id: str,
    medication: str,
    label_title: str,
    label_excerpts: dict[str, str],
    medlineplus_record: dict[str, Any] | None = None,
    label_gap: str | None = None,
    sources_checked: list[str] | None = None,
    reference_url: str | None = None,
) -> str | None:
    """Answer from FDA label and/or MedlinePlus after both are checked."""
    result = _format_dual_source_patient_answer(
        gap_id=gap_id,
        medication=medication,
        label_title=label_title,
        label_excerpts=label_excerpts,
        medlineplus_record=medlineplus_record,
        label_gap=label_gap,
        sources_checked=sources_checked,
        reference_url=reference_url,
    )
    return result.get("text") if isinstance(result, dict) else None


def _try_medlineplus_followup_answer(
    *,
    question: str,
    question_id: str | None,
    topic_gap: str | None,
    medication: str,
    medlineplus_record: dict[str, Any] | None,
) -> str | None:
    """Patient follow-up grounded in MedlinePlus when the page has matching text."""
    if not isinstance(medlineplus_record, dict):
        return None

    gap_key = str(topic_gap or "").strip() or None
    patterns = _medlineplus_patterns_for_question(question, question_id, gap_key)
    if not patterns:
        return None

    mp_text = _medlineplus_patient_excerpt(medlineplus_record, gap_key, question_id=question_id)
    sentences = _sentences_matching_patterns(mp_text, patterns)
    if not sentences:
        return None

    med = str(medication or "this medication").strip() or "this medication"
    rank_gap = gap_key or "storage"

    def _rank(sentence: str) -> int:
        return _gap_sentence_rank(rank_gap, sentence) if rank_gap in _LABEL_GAP_SPECS else len(sentence)

    lead = max(sentences, key=_rank)
    lines = [
        f"According to MedlinePlus, {_sentence_for_attribution(lead)}",
        "",
        f"Ask your doctor or pharmacist for personalized advice about {med}.",
    ]
    return "\n".join(lines)


def _is_food_administration_question(
    question: str,
    *,
    question_id: str | None = None,
) -> bool:
    spec = _LABEL_GAP_SPECS["with_food"]
    qid = str(question_id or "").strip()
    if qid in spec["question_ids"]:
        return True
    q = str(question or "")
    return any(pattern.search(q) for pattern in spec["question_patterns"])


def _label_section_keys_for_gap(
    label_excerpts: dict[str, str],
    preferred: list[str],
    gap_id: str,
) -> list[str]:
    """DailyMed section keys whose excerpt text matches a patient topic."""
    spec = _LABEL_GAP_SPECS.get(gap_id)
    if not spec:
        return [
            key for key in preferred
            if str(label_excerpts.get(key) or "").strip()
        ]
    keys: list[str] = []
    for key in preferred:
        text = str(label_excerpts.get(key) or "").strip()
        if not text:
            continue
        if any(pattern.search(text) for pattern in spec["label_patterns"]):
            keys.append(key)
    return keys


def _label_section_keys_with_food_guidance(
    label_excerpts: dict[str, str],
    preferred: list[str],
) -> list[str]:
    """DailyMed section keys whose excerpt text mentions food / meals / stomach."""
    return _label_section_keys_for_gap(label_excerpts, preferred, "with_food")


def _patient_topic_has_label_guidance(
    gap_id: str | None,
    label_excerpts: dict[str, str],
    preferred: list[str],
) -> bool:
    if not gap_id:
        return any(str(label_excerpts.get(key) or "").strip() for key in preferred)
    return bool(_label_section_keys_for_gap(label_excerpts, preferred, gap_id))


def _patient_topic_has_medlineplus_guidance(
    gap_id: str | None,
    medlineplus_record: dict[str, Any] | None,
) -> bool:
    if not gap_id or not isinstance(medlineplus_record, dict):
        return False
    return bool(_gap_medlineplus_sentences(medlineplus_record, gap_id))


def _medlineplus_administration_excerpt(record: dict[str, Any] | None) -> str:
    if not isinstance(record, dict):
        return ""
    return str(
        record.get("administration_excerpt")
        or record.get("administration_summary")
        or ""
    ).strip()


def _collect_food_evidence_links(
    *,
    medication: str,
    ingredient: str,
    question: str,
    packet: dict[str, Any],
    doc: dict[str, Any],
    label_excerpts: dict[str, str],
    question_id: str | None = None,
    label_gap: str | None = None,
    medlineplus_administration: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Source links when the question is food / meal timing."""
    links: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(item: dict[str, Any]) -> None:
        cleaned = str(item.get("reference_url") or item.get("url") or "").strip()
        if not cleaned or not cleaned.lower().startswith("http"):
            return
        key = cleaned.lower()
        if key in seen:
            return
        seen.add(key)
        links.append({**item, "reference_url": cleaned})

    setid = _resolve_setid(packet, doc)
    title = _label_title(packet, doc, medication, setid)
    preferred = _preferred_sections_for_question(question, question_id)
    section_keys = _label_section_keys_with_food_guidance(label_excerpts, preferred)
    mp_record = medlineplus_administration
    mp_excerpt = _medlineplus_administration_excerpt(mp_record)

    specific_setid = str(setid or "").strip()
    has_label_food = bool(section_keys)
    has_mp_food = bool(mp_excerpt)

    if has_label_food and specific_setid and not specific_setid.startswith("fixture"):
        for section_key in section_keys[:2]:
            section_name = dailymed_section_label(section_key) or section_key.replace("_", " ").title()
            url = dailymed_section_url(specific_setid, section_key)
            if not url:
                continue
            add({
                "source": "FDA DailyMed",
                "section": section_name,
                "document_title": title,
                "setid": specific_setid,
                "priority": "high",
                "reference_url": url,
                "role": "primary",
            })

    if isinstance(mp_record, dict) and (mp_record.get("reference_url") or mp_record.get("database_url")):
        add({
            "source": "MedlinePlus",
            "section": "How to take this medicine" if has_mp_food else "Patient drug information",
            "document_title": (
                mp_record.get("document_title")
                or mp_record.get("title")
                or ingredient
                or medication
            ),
            "priority": "high",
            "reference_url": mp_record.get("reference_url") or mp_record.get("database_url"),
            "role": "primary",
            "rxcui": mp_record.get("rxcui"),
        })

    return links


def _food_administration_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return []
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    hits: list[str] = []
    for sentence in sentences:
        block = sentence.strip()
        if not block:
            continue
        lower = block.lower()
        if not any(cue in lower for cue in (
            "with food",
            "without food",
            "empty stomach",
            "upset stomach",
            "with milk",
            "before meals",
            "after meals",
            "with meals",
            "low-sodium",
            "low-salt",
            "potassium-rich",
            "high-protein diet",
            "dietary instruction",
        )):
            continue
        if block not in hits:
            hits.append(block)

    def _rank(sentence: str) -> tuple[int, int]:
        lower = sentence.lower()
        take_with = 2 if re.search(r"take .+ with (food|milk)", lower) else 0
        food = 1 if "food" in lower or "meal" in lower or "stomach" in lower else 0
        return (take_with, food)

    hits.sort(key=_rank, reverse=True)
    return hits


def _label_food_sentences(label_excerpts: dict[str, str]) -> list[str]:
    spec = _LABEL_GAP_SPECS["with_food"]
    return _food_administration_sentences(
        _label_text_for_sections(label_excerpts, spec["sections"])
    )


def _medlineplus_food_sentences(record: dict[str, Any] | None) -> list[str]:
    if not isinstance(record, dict):
        return []
    text = _medlineplus_administration_excerpt(record)
    if not text:
        text = str(record.get("administration_summary") or "").strip()
    return _food_administration_sentences(text)


def _pick_food_lead_sentence(sentences: list[str]) -> str | None:
    if not sentences:
        return None
    take_with = next(
        (s for s in sentences if re.search(r"take .+ with (food|milk)", s, re.I)),
        None,
    )
    return take_with or sentences[0]


def _pick_dietary_sentence(sentences: list[str], *, exclude: list[str]) -> str | None:
    for sentence in sentences:
        if sentence in exclude:
            continue
        if re.search(
            r"low-sodium|low-salt|potassium-rich|high-protein diet|dietary instruction",
            sentence,
            re.I,
        ):
            return sentence
    return None


def format_food_administration_answer(
    *,
    medication: str,
    label_excerpts: dict[str, str],
    medlineplus_record: dict[str, Any] | None = None,
    label_title: str | None = None,
) -> str | None:
    """Build a patient answer after checking FDA label and MedlinePlus."""
    med = str(medication or "this medication").strip() or "this medication"
    return format_dual_source_gap_answer(
        gap_id="with_food",
        medication=med,
        label_title=str(label_title or med),
        label_excerpts=label_excerpts,
        medlineplus_record=medlineplus_record,
    )


def _fetch_medlineplus_administration_record(ingredient: str, medication: str) -> dict[str, Any] | None:
    return _fetch_medlineplus_for_question(
        ingredient,
        medication,
        "Should I take this with food?",
        "with_food",
        "with_food",
    )


def detect_label_gap(
    question: str,
    label_excerpts: dict[str, str],
    *,
    question_id: str | None = None,
    label_sections_full: dict[str, str] | None = None,
) -> str | None:
    """Return a gap topic id when the question asks for label detail that isn't present."""
    search_sections = label_sections_full or label_excerpts
    qid = str(question_id or "").strip()
    q = str(question or "")

    for gap_id, spec in _LABEL_GAP_SPECS.items():
        id_match = qid in spec["question_ids"]
        pattern_match = any(p.search(q) for p in spec["question_patterns"])
        if not (id_match or pattern_match):
            continue
        label_text = _label_text_for_sections(search_sections, spec["sections"])
        if not label_text:
            return gap_id
        if not any(p.search(label_text) for p in spec["label_patterns"]):
            return gap_id
    return None


def format_label_gap_answer(
    *,
    gap_id: str,
    medication: str,
    label_title: str,
    sources_checked: list[str] | None = None,
) -> dict[str, Any] | None:
    """Build general-safety guidance when approved sources lack topic-specific instructions."""
    spec = _LABEL_GAP_SPECS.get(gap_id)
    if not spec:
        return None

    med = str(medication or "this medication").strip() or "this medication"
    title = str(label_title or med).strip() or med
    topic = str(spec.get("topic") or gap_id.replace("_", " "))
    guidance = spec.get("general_guidance")
    consult = str(
        spec.get("gap_consult")
        or spec.get("consult")
        or "Consult your doctor or pharmacist for personalized advice."
    ).format(med=med)
    checked = sources_checked or ["FDA DailyMed", "MedlinePlus"]
    checked_text = " and ".join(checked)

    lines: list[str] = []
    if guidance:
        lines.append("General safety guidance (not specific to your prescription label):")
        lines.append("")
        lines.append(f"Generally, {str(guidance).format(med=med)}")
        lines.append("")
    lines.append(
        f"We checked {checked_text} for {med}. Neither source includes specific "
        f"instructions for {topic}."
    )
    lines.append("")
    lines.append(consult)
    return {
        "text": "\n".join(lines),
        "metadata": [],
        "sources_checked": checked,
        "guidance_type": "general_safety",
    }


def format_label_gap_answer_text(
    *,
    gap_id: str,
    medication: str,
    label_title: str,
    sources_checked: list[str] | None = None,
) -> str | None:
    result = format_label_gap_answer(
        gap_id=gap_id,
        medication=medication,
        label_title=label_title,
        sources_checked=sources_checked,
    )
    return result.get("text") if isinstance(result, dict) else None


_EXPERIENCING_SYMPTOM_RE = re.compile(
    r"I(?:'m| am) experiencing (.+?) while taking",
    re.IGNORECASE,
)
_SYMPTOM_SPLIT_RE = re.compile(r"\s+or\s+|\s*,\s*", re.IGNORECASE)

_RELATED_SYMPTOM_TERMS: dict[str, set[str]] = {
    "rash": {"itching", "pruritus"},
    "itching": {"rash", "pruritus"},
    "pruritus": {"rash", "itching"},
    "nausea": {"upset stomach", "vomiting"},
    "upset stomach": {"nausea", "vomiting"},
    "vomiting": {"nausea", "upset stomach"},
    "dizziness": {"lightheaded", "lightheadedness"},
    "lightheaded": {"dizziness", "lightheadedness"},
    "lightheadedness": {"dizziness", "lightheaded"},
    "tiredness": {"fatigue", "excessive tiredness"},
    "fatigue": {"tiredness", "excessive tiredness"},
    "excessive tiredness": {"tiredness", "fatigue"},
}


def _symptom_terms_are_related(left: str, right: str) -> bool:
    a = str(left or "").strip().lower()
    b = str(right or "").strip().lower()
    if not a or not b:
        return False
    return b in _RELATED_SYMPTOM_TERMS.get(a, set()) or a in _RELATED_SYMPTOM_TERMS.get(b, set())


def _unmatched_symptom_terms(terms: list[str], mp_items: list[str]) -> list[str]:
    matched = [
        term
        for term in terms
        if any(re.search(re.escape(term), item, re.I) for item in mp_items)
    ]
    unmatched = [
        term
        for term in terms
        if term not in matched
    ]
    if not matched:
        return unmatched
    return [
        term
        for term in unmatched
        if not any(_symptom_terms_are_related(term, hit) for hit in matched)
    ]


def _experiencing_symptom_phrase(question: str) -> str:
    match = _EXPERIENCING_SYMPTOM_RE.search(str(question or ""))
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1)).strip()


def _experiencing_symptom_terms(question: str) -> list[str]:
    phrase = _experiencing_symptom_phrase(question)
    if not phrase:
        return []
    terms = [part.strip() for part in _SYMPTOM_SPLIT_RE.split(phrase) if part.strip()]
    return terms or [phrase]


def _symptom_search_patterns(terms: list[str]) -> tuple[re.Pattern[str], ...]:
    patterns: list[re.Pattern[str]] = []
    for term in terms:
        clean = str(term or "").strip()
        if not clean:
            continue
        patterns.append(re.compile(re.escape(clean), re.IGNORECASE))
    return tuple(patterns)


def _side_effect_label_sentences(
    label_excerpts: dict[str, str],
    patterns: tuple[re.Pattern[str], ...],
    *,
    label_sections_full: dict[str, str] | None = None,
) -> list[str]:
    if not patterns:
        return []
    sections = (
        "adverse_reactions",
        "warnings",
        "boxed_warning",
        "patient_package_insert",
        "medication_guide",
    )
    source = label_sections_full or label_excerpts
    text = _label_text_for_sections(source, sections)
    return _sentences_matching_patterns(text, patterns)


def _side_effect_medlineplus_sentences(
    record: dict[str, Any] | None,
    patterns: tuple[re.Pattern[str], ...],
) -> list[str]:
    if not isinstance(record, dict) or not patterns:
        return []
    text = str(
        record.get("side_effects_summary")
        or record.get("side_effects_excerpt")
        or ""
    ).strip()
    return _sentences_matching_patterns(text, patterns)


def _matching_fda_adverse_reaction_items(
    items: list[str] | None,
    patterns: tuple[re.Pattern[str], ...],
) -> list[str]:
    if not items or not patterns:
        return []
    hits: list[str] = []
    for item in items:
        text = str(item or "").strip()
        if not text:
            continue
        if any(pattern.search(text) for pattern in patterns) and text not in hits:
            hits.append(text)
    return hits


def _matching_medlineplus_side_effect_items(
    record: dict[str, Any] | None,
    patterns: tuple[re.Pattern[str], ...],
) -> list[str]:
    if not isinstance(record, dict) or not patterns:
        return []
    hits: list[str] = []
    for item in (record.get("side_effect_items") or []) + (record.get("serious_side_effect_items") or []):
        text = str(item or "").strip()
        if not text:
            continue
        if any(pattern.search(text) for pattern in patterns) and text not in hits:
            hits.append(text)
    return hits


def build_side_effect_symptom_options(medication: str) -> list[dict[str, Any]]:
    """Medication-specific symptom chips from MedlinePlus common side effects."""
    name = str(medication or "").strip()
    if not name:
        return []
    try:
        from backend.services.evidence.medlineplus import (
            enrich_medlineplus_side_effects,
            fetch_medlineplus_drug,
            side_effect_symptom_options,
        )

        packets = load_medication_knowledge([name], fetch_remote=True)
        packet = packets[0] if packets else {}
        ingredient = resolve_medication_ingredient(name) or packet.get("ingredient") or name

        for lookup in dict.fromkeys([ingredient, name]):
            if not str(lookup or "").strip():
                continue
            mp = fetch_medlineplus_drug(lookup)
            if not mp:
                continue
            mp = enrich_medlineplus_side_effects(mp) or mp
            options = side_effect_symptom_options(mp, limit=11)
            if options:
                return options
        return []
    except Exception:
        return []


_SIDE_EFFECT_OVERVIEW_QUESTION_IDS = frozenset({
    "side_effects",
    "serious_warnings",
    "symptoms_monitor",
})

_FDA_ADVERSE_ITEM_NOISE_RE = re.compile(
    r"\[see\b|precautions\s*\(|warnings\s*\(|adverse reactions\s*\(",
    re.I,
)


def _display_side_effect_item(item: str) -> str | None:
    text = re.sub(r"\s+", " ", str(item or "")).strip(" ,;.")
    if not text or len(text) < 3:
        return None
    if _FDA_ADVERSE_ITEM_NOISE_RE.search(text):
        return None
    for prefix in ("Common:", "Very common:", "Uncommon:", "Rare:"):
        if text.lower().startswith(prefix.lower()):
            text = text.split(":", 1)[-1].strip(" ,;.")
    if len(text) > 100:
        text = text[:97].rstrip(" ,;.") + "…"
    return text or None


def _format_side_effect_list(items: list[str], *, limit: int = 6) -> str:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in items:
        text = _display_side_effect_item(raw)
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
        if len(cleaned) >= limit:
            break
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} and {cleaned[1]}"
    return ", ".join(cleaned[:-1]) + f", and {cleaned[-1]}"


def _warning_sentences_from_label(label_sections_full: dict[str, str] | None) -> list[str]:
    if not label_sections_full:
        return []
    text = _label_text_for_sections(
        label_sections_full,
        ("boxed_warning", "warnings", "warnings_and_precautions", "adverse_reactions"),
    )
    sentences: list[str] = []
    for sentence in re.split(r"(?<=[.;])\s+", text):
        cleaned = sentence.strip()
        if not cleaned:
            continue
        lower = cleaned.lower()
        if any(
            token in lower
            for token in (
                "call your doctor",
                "seek emergency",
                "emergency room",
                "life-threatening",
                "serious",
                "stop taking",
                "discontinue",
            )
        ):
            sentences.append(cleaned[:220])
    return sentences[:3]


def _try_general_side_effects_answer(
    *,
    question_id: str | None,
    medication: str,
    label_title: str,
    medlineplus_record: dict[str, Any] | None,
    label_adverse_reaction_items: list[str] | None,
    label_sections_full: dict[str, str] | None,
) -> str | None:
    """Overview answers for side-effect topic chips (not symptom-specific follow-ups)."""
    qid = str(question_id or "").strip()
    if qid not in _SIDE_EFFECT_OVERVIEW_QUESTION_IDS:
        return None

    med = str(medication or "this medication").strip() or "this medication"
    title = str(label_title or med).strip() or med
    mp = medlineplus_record if isinstance(medlineplus_record, dict) else {}
    consult = (
        f"Contact your doctor or pharmacist if you have questions about side effects, "
        f"or if symptoms are severe, persistent, or worrying while taking {med}."
    )

    lines: list[str] = []

    if qid == "serious_warnings":
        serious_mp = _format_side_effect_list(
            list(mp.get("serious_side_effect_items") or []),
            limit=4,
        )
        warning_sentences = _warning_sentences_from_label(label_sections_full)
        if serious_mp:
            lines.append(
                f"According to MedlinePlus, serious side effects of {med} can include "
                f"{serious_mp}."
            )
        if warning_sentences:
            lead = _sentence_for_attribution(warning_sentences[0])
            lines.append(f"According to the FDA label for {title}, {lead}")
        if not lines:
            return None
        lines.append("")
        lines.append(
            "Seek emergency care for trouble breathing, chest pain, fainting, "
            "severe rash, or other symptoms that feel urgent."
        )
        lines.append("")
        lines.append(consult)
        return "\n".join(lines)

    mp_items = _format_side_effect_list(list(mp.get("side_effect_items") or []), limit=6)
    fda_items = _format_side_effect_list(list(label_adverse_reaction_items or []), limit=6)

    if mp_items and fda_items:
        lines.append(
            f"According to MedlinePlus, common side effects of {med} may include {mp_items}."
        )
        lines.append(
            f"The FDA label also lists adverse reactions such as {fda_items}."
        )
    elif mp_items:
        lines.append(
            f"According to MedlinePlus, side effects of {med} may include {mp_items}."
        )
    elif fda_items:
        lines.append(
            f"According to the FDA label for {title}, reported adverse reactions "
            f"include {fda_items}."
        )
    else:
        summary = str(mp.get("side_effects_summary") or "").strip()
        if summary:
            first_sentence = re.split(r"(?<=[.!?])\s+", summary, maxsplit=1)[0].strip()
            if first_sentence:
                lines.append(
                    f"According to MedlinePlus, {_sentence_for_attribution(first_sentence)}"
                )
        if not lines:
            return None

    if qid == "symptoms_monitor":
        watch = _format_side_effect_list(
            list(mp.get("serious_side_effect_items") or []),
            limit=3,
        )
        if watch:
            lines.append(f"MedlinePlus also notes serious symptoms to watch for, such as {watch}.")

    lines.append("")
    lines.append(consult)
    return "\n".join(lines)


def _try_experiencing_side_effect_answer(
    *,
    question: str,
    medication: str,
    label_title: str,
    label_excerpts: dict[str, str],
    medlineplus_record: dict[str, Any] | None,
    label_sections_full: dict[str, str] | None = None,
    label_adverse_reaction_items: list[str] | None = None,
) -> str | None:
    """Ground experiential side-effect replies in MedlinePlus and FDA label text."""
    terms = _experiencing_symptom_terms(question)
    patterns = _symptom_search_patterns(terms)
    if not patterns:
        return None

    med = str(medication or "this medication").strip() or "this medication"
    title = str(label_title or med).strip() or med
    symptom_phrase = _experiencing_symptom_phrase(question) or "this symptom"
    consult = (
        f"Contact your doctor or pharmacist if {symptom_phrase} is severe, "
        f"does not go away, or worries you while taking {med}."
    )

    mp_items = _matching_medlineplus_side_effect_items(medlineplus_record, patterns)
    mp_sentences = _side_effect_medlineplus_sentences(medlineplus_record, patterns)
    label_sentences = _side_effect_label_sentences(
        label_excerpts,
        patterns,
        label_sections_full=label_sections_full,
    )
    fda_items = _matching_fda_adverse_reaction_items(label_adverse_reaction_items, patterns)

    if mp_items or mp_sentences:
        if mp_items:
            lead = _experiencing_medlineplus_lead(
                medication=med,
                mp_items=mp_items,
                terms=terms,
            )
        else:
            lead = next(
                (sentence for sentence in mp_sentences if not _is_broad_side_effect_summary(sentence)),
                "",
            )
        if lead:
            lines = [
                f"According to MedlinePlus, {_sentence_for_attribution(lead)}",
                "",
                consult,
            ]
            return "\n".join(lines)

    if label_sentences or fda_items:
        lead = _experiencing_fda_lead(
            symptom_phrase=symptom_phrase,
            fda_items=fda_items,
            label_sentences=label_sentences,
            patterns=patterns,
        )
        lines = [
            f"According to the FDA label for {title}, {lead}",
            "",
            consult,
        ]
        return "\n".join(lines)

    if isinstance(medlineplus_record, dict) and (
        medlineplus_record.get("side_effect_items")
        or medlineplus_record.get("serious_side_effect_items")
        or medlineplus_record.get("side_effects_summary")
    ):
        lines = [
            (
                f"According to MedlinePlus, {symptom_phrase} is not listed among the "
                f"common or serious side effects described for {med}."
            ),
            "",
            consult,
        ]
        return "\n".join(lines)

    return None


def format_medication_question_fallback(
    *,
    medication: str,
    question: str = "",
    question_id: str | None = None,
    sources_checked: list[str] | None = None,
) -> dict[str, Any]:
    """Honest reply when approved patient-information sources do not cover the question."""
    med = str(medication or "this medication").strip() or "this medication"
    checked = sources_checked or ["FDA DailyMed", "MedlinePlus"]
    checked_text = " and ".join(checked)
    if str(question_id or "").strip() == "experiencing_side_effect":
        symptom_phrase = _experiencing_symptom_phrase(question) or "this symptom"
        text = (
            f"We checked {checked_text} for {med}, but neither source clearly states "
            f"whether {symptom_phrase} is a known side effect.\n\n"
            f"Contact your doctor or pharmacist if {symptom_phrase} is severe, "
            f"does not go away, or worries you while taking {med}."
        )
    else:
        text = (
            f"We checked {checked_text} for {med}, but neither source includes enough "
            f"information to answer that safely. A pharmacist or doctor can help with "
            f"this question."
        )
    return {
        "text": text,
        "metadata": [],
        "sources_checked": checked,
        "guidance_type": "fallback",
    }


def try_deterministic_medication_answer(context: dict[str, Any]) -> str:
    """
    Patient medication reply grounded in FDA label and MedlinePlus.

    Always checks both sources and never calls an LLM — returns a concise,
    helpful instruction from parsed label text, or an honest fallback when both
    sources are silent on the topic.
    """
    question = str(context.get("question") or "")
    question_id = context.get("question_id")
    mp_record = context.get("medlineplus_record") or context.get("medlineplus_administration")
    medication = str(context.get("medication") or "this medication")
    label_title = str(context.get("label_title") or medication)
    label_excerpts = context.get("label_excerpts") or {}
    label_sections_full = context.get("label_sections_full") or {}
    label_adverse_reaction_items = context.get("label_adverse_reaction_items") or []
    label_search = label_sections_full or label_excerpts
    sources_checked = _approved_patient_sources_checked(
        label_excerpts=label_search,
        medlineplus_record=mp_record,
    )
    context["sources_checked"] = sources_checked

    topic_gap = context.get("label_gap") or _infer_patient_topic_gap(
        question,
        question_id=question_id,
    )

    if str(question_id or "").strip() == "experiencing_side_effect":
        experiential = _try_experiencing_side_effect_answer(
            question=question,
            medication=medication,
            label_title=label_title,
            label_excerpts=label_excerpts,
            medlineplus_record=mp_record,
            label_sections_full=label_sections_full,
            label_adverse_reaction_items=label_adverse_reaction_items,
        )
        if experiential:
            context["guidance_type"] = "sourced"
            context["answer_metadata"] = []
            return experiential
        return _apply_answer_result(
            context,
            format_medication_question_fallback(
                medication=medication,
                question=question,
                question_id=question_id,
                sources_checked=sources_checked,
            ),
        ) or ""

    if str(question_id or "").strip() in _SIDE_EFFECT_OVERVIEW_QUESTION_IDS:
        overview = _try_general_side_effects_answer(
            question_id=question_id,
            medication=medication,
            label_title=label_title,
            medlineplus_record=mp_record,
            label_adverse_reaction_items=label_adverse_reaction_items,
            label_sections_full=label_sections_full,
        )
        if overview:
            context["guidance_type"] = "sourced"
            context["answer_metadata"] = []
            return overview

    if topic_gap:
        if topic_gap == "with_food" or _is_food_administration_question(
            question,
            question_id=question_id,
        ):
            food_answer = format_food_administration_answer(
                medication=medication,
                label_excerpts=label_search,
                medlineplus_record=mp_record,
                label_title=label_title,
            )
            if food_answer:
                context["guidance_type"] = "sourced"
                context["answer_metadata"] = []
                return food_answer

        dual_result = _format_dual_source_patient_answer(
            gap_id=str(topic_gap),
            medication=medication,
            label_title=label_title,
            label_excerpts=label_search,
            medlineplus_record=mp_record,
            label_gap=str(context.get("label_gap") or "").strip() or None,
            sources_checked=sources_checked,
            reference_url=context.get("reference_url"),
        )
        dual_answer = _apply_answer_result(context, dual_result)
        if dual_answer:
            return dual_answer

        label_sentences = _gap_label_sentences(label_search, str(topic_gap))
        mp_sentences = _gap_medlineplus_sentences(mp_record, str(topic_gap))
        if not label_sentences and not mp_sentences:
            gap_answer = _apply_answer_result(
                context,
                format_label_gap_answer(
                    gap_id=str(topic_gap),
                    medication=medication,
                    label_title=label_title,
                    sources_checked=sources_checked,
                ),
            )
            if gap_answer:
                return gap_answer

        if context.get("label_gap") == topic_gap:
            gap_answer = _apply_answer_result(
                context,
                format_label_gap_answer(
                    gap_id=str(topic_gap),
                    medication=medication,
                    label_title=label_title,
                    sources_checked=sources_checked,
                ),
            )
            if gap_answer:
                return gap_answer

        gap_answer = _apply_answer_result(
            context,
            format_label_gap_answer(
                gap_id=str(topic_gap),
                medication=medication,
                label_title=label_title,
                sources_checked=sources_checked,
            ),
        )
        if gap_answer:
            return gap_answer

    followup = _try_medlineplus_followup_answer(
        question=question,
        question_id=question_id,
        topic_gap=topic_gap,
        medication=medication,
        medlineplus_record=mp_record,
    )
    if followup:
        context["guidance_type"] = "sourced"
        context["answer_metadata"] = (
            [_medlineplus_answer_metadata(medication, str(topic_gap or "general"), mp_record)]
            if isinstance(mp_record, dict)
            else []
        )
        return followup

    return _apply_answer_result(
        context,
        format_medication_question_fallback(
            medication=medication,
            question=question,
            question_id=question_id,
            sources_checked=sources_checked,
        ),
    ) or ""


def build_medication_question_context(
    *,
    medication: str,
    question: str,
    facts: dict[str, Any] | None = None,
    question_id: str | None = None,
) -> dict[str, Any]:
    """
    Build a slim LLM context for one medication question.

    Uses local DailyMed / dose-document labeling — not a full regimen review.
    """
    facts = facts or {}
    name = str(medication or "").strip()
    packets = load_medication_knowledge([name], fetch_remote=True)
    packet = packets[0] if packets else {}
    ingredient = resolve_medication_ingredient(name) or packet.get("ingredient") or _normalize(name)
    doc = _dose_excerpt(ingredient or name)
    setid = _resolve_setid(packet, doc)

    if not setid:
        try:
            match = (search_dailymed(name) or {}).get("primary_match") or {}
            setid = str(match.get("setid") or "").strip() or None
        except Exception:
            pass

    sections: dict[str, Any] = {}
    if setid:
        sections.update(fetch_medication_qa_sections(setid))

    # Allergy-oriented fetch may add contraindications/warnings when SPL parse missed them.
    try:
        from backend.services.clinical.allergy_detection import _get_label_sections_for_med

        med = {
            "raw_name": name,
            "generic_name": ingredient or name.lower(),
            "status": "found",
        }
        allergy_sections = _get_label_sections_for_med(
            med,
            dose_documents={(ingredient or name.lower()): doc},
        ) or {}
        for key, value in allergy_sections.items():
            if key.startswith("_"):
                continue
            if key not in sections or not sections.get(key):
                sections[key] = value
    except Exception:
        pass

    dosing = doc.get("dosing_excerpt") or sections.get("dosing_excerpt") or ""
    signals = packet.get("signals") or extract_label_signals(sections, extra_text=dosing)

    label_sections_full = {
        key: str(value or "").strip()
        for key, value in sections.items()
        if not str(key).startswith("_") and str(value or "").strip()
    }
    label_adverse_reaction_items = extract_fda_adverse_reaction_items(
        label_sections_full.get("adverse_reactions") or ""
    )
    label_bits = _build_label_excerpts_for_llm(
        sections,
        question=question,
        question_id=question_id,
    )

    if dosing and "dosage_and_administration" not in label_bits:
        label_bits["dosage_and_administration"] = truncate_qa_section_text(str(dosing), 1200)

    label_title = _label_title(packet, doc, name, setid)
    label_gap = detect_label_gap(
        question,
        label_bits,
        question_id=question_id,
        label_sections_full=label_sections_full,
    )
    topic_gap = label_gap or _infer_patient_topic_gap(question, question_id=question_id)
    medlineplus_record = _fetch_medlineplus_for_question(
        ingredient or name,
        name,
        question,
        question_id,
        topic_gap,
    )
    evidence = _collect_evidence_links(
        medication=name,
        ingredient=ingredient or name,
        question=question,
        packet={**packet, "setid": setid, "title": label_title},
        doc={**doc, "setid": setid, "title": label_title},
        label_excerpts=label_bits,
        question_id=question_id,
        label_gap=label_gap,
        medlineplus_record=medlineplus_record,
    )
    primary_url = (
        (evidence[0].get("reference_url") if evidence else None)
        or (dailymed_drug_info_url(setid) if setid else None)
        or packet.get("reference_url")
        or doc.get("reference_url")
    )

    source_excerpts = _collect_source_excerpts_for_medication_question(
        medication=name,
        ingredient=ingredient or name,
        question=question,
        label_excerpts=label_bits,
        evidence=evidence,
        reference_url=primary_url,
        question_id=question_id,
        label_gap=label_gap,
        medlineplus_record=medlineplus_record,
    )

    return {
        "mode": "medication_question",
        "principle": "minimum_information",
        "medication": name,
        "ingredient": ingredient,
        "label_title": label_title,
        "question": str(question or "").strip(),
        "question_id": question_id,
        "label_gap": label_gap,
        "medlineplus_record": medlineplus_record,
        "medlineplus_administration": medlineplus_record,
        "patient_facts": {
            key: value
            for key, value in (facts or {}).items()
            if value is not None and value != ""
        },
        "reference_url": primary_url,
        "setid": setid,
        "evidence": evidence,
        "source_excerpts": source_excerpts,
        "label_signals": {k: v for k, v in (signals or {}).items() if v},
        "label_excerpts": label_bits,
        "label_sections_full": label_sections_full,
        "label_adverse_reaction_items": label_adverse_reaction_items,
        "coverage_note": (
            "Answer only the patient's question using label_excerpts, source_excerpts, "
            "and patient_facts. Always check both FDA DailyMed and MedlinePlus for "
            "patient medication questions. source_excerpts may include any or all of "
            "FDA DailyMed, MotherToBaby, and MedlinePlus — treat them as equal "
            "co-sources (no primary/supporting hierarchy). For patient follow-up "
            "questions, prefer MedlinePlus patient drug information when it answers "
            "the question. Never invent details that "
            "are not explicitly stated in those excerpts. Give one concise, helpful "
            "instruction that directly answers the question. When only one source "
            "has pertinent guidance, attribute and cite only that source — do not "
            "mention that the other source is silent. When sources disagree, use the "
            "clearer patient-facing guidance. Do not add background context (for example, "
            "upset stomach) when a direct instruction already answers the question. "
            "If label_gap is set and neither source answers the question, use a "
            "deterministic gap reply (label missing + optional Generally counseling) "
            "instead of free-form guessing. "
            "Suggest discussing with a doctor or pharmacist for personal medical advice."
        ),
    }
