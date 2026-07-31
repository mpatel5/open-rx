"""
Multi-source grounding for patient "Questions to Ask" → answer content.

Pregnancy / lactation / allergy answers may draw from any or all of:
  • FDA DailyMed label excerpts
  • MotherToBaby fact-sheet excerpts
  • MedlinePlus pregnancy-page excerpts (not ASHP Connect summary text)

Sources are co-equal — no primary/supporting hierarchy in answer grounding.
"""

from __future__ import annotations

import re
from typing import Any

_REPRODUCTIVE_RE = re.compile(
    r"pregnan|pregnant|trimester|breastfeed|nursing|lactat|birth defect|fertil",
    re.IGNORECASE,
)
_ALLERGY_RE = re.compile(r"allerg|anaphyla|hypersensitiv", re.IGNORECASE)
_CO_SOURCE_RE = re.compile(
    r"dailymed|fda\s*label|mothertobaby|mother to baby|medlineplus|medline plus",
    re.IGNORECASE,
)


def _truncate(text: str, limit: int = 700) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _source_family(raw: str) -> str | None:
    text = str(raw or "").lower()
    if "mothertobaby" in text or "mother to baby" in text:
        return "MotherToBaby"
    if "medlineplus" in text or "medline plus" in text:
        return "MedlinePlus"
    if "dailymed" in text or "fda label" in text or text.strip() == "fda":
        return "FDA DailyMed"
    return None


def question_topic(question: str) -> str | None:
    q = str(question or "")
    if _REPRODUCTIVE_RE.search(q):
        return "reproductive"
    if _ALLERGY_RE.search(q):
        return "allergy"
    return None


def _med_token(name: str) -> str:
    return str(name or "").strip().lower().split()[0] if name else ""


def _action_topic_blob(action: dict) -> str:
    return " ".join(
        str(action.get(key) or "")
        for key in (
            "category",
            "headline",
            "finding_type",
            "action",
            "reason",
            "plain_language",
        )
    ).lower()


def action_aligns_with_topic(action: dict, topic: str | None) -> bool:
    """True when a finding matches the ask topic (pregnancy vs allergy, etc.)."""
    if not topic:
        return True
    blob = _action_topic_blob(action)
    if topic == "reproductive":
        return bool(_REPRODUCTIVE_RE.search(blob))
    if topic == "allergy":
        return "allerg" in blob
    return True


def _item_text_blob(item: dict) -> str:
    return " ".join(
        str(item.get(key) or "")
        for key in (
            "source",
            "section",
            "evidence_excerpt",
            "excerpt",
            "citation",
            "document_title",
            "title",
            "reference_url",
            "url",
        )
    ).lower()


def evidence_item_relevant_to_topic(
    family: str | None,
    item: dict | None,
    topic: str | None,
) -> bool:
    """
    Keep only source rows that fit the ask topic.

    Pregnancy asks → DailyMed / MotherToBaby / MedlinePlus pregnancy signal.
    Allergy asks → allergy/contraindication sources — never MotherToBaby.
    """
    if not topic or not isinstance(item, dict):
        return True
    family_name = family or _source_family(
        f"{item.get('source') or ''} {item.get('reference_url') or item.get('url') or ''}"
    )
    blob = _item_text_blob(item)

    if topic == "allergy":
        if family_name == "MotherToBaby":
            return False
        if _REPRODUCTIVE_RE.search(blob) and not (
            _ALLERGY_RE.search(blob) or "contraindic" in blob
        ):
            return False
        return True

    if topic == "reproductive":
        if family_name == "MotherToBaby":
            return True
        if _ALLERGY_RE.search(blob) and not _REPRODUCTIVE_RE.search(blob):
            return False
        # Drop pure contraindication/hypersensitivity rows with no pregnancy signal.
        if (
            re.search(r"contraindic|hypersensitiv|adverse.?reaction", blob)
            and not _REPRODUCTIVE_RE.search(blob)
        ):
            return False
        return True

    return True


def matching_actions_for_question(question: str, actions: list[dict] | None) -> list[dict]:
    """Score review actions that share a med (+ topic) with the question."""
    q = str(question or "").lower()
    if not q or not actions:
        return []

    topic = question_topic(q)
    scored: list[tuple[int, dict]] = []
    for action in actions:
        if not isinstance(action, dict):
            continue
        med = str(action.get("medication") or "")
        med_l = med.lower()
        token = _med_token(med)
        blob = _action_topic_blob(action)
        if med_l and med_l not in q and not (len(token) >= 4 and token in q):
            # Cost / regimen-wide questions still benefit from topic match.
            if topic == "reproductive" and _REPRODUCTIVE_RE.search(blob):
                scored.append((2, action))
            elif topic == "allergy" and "allerg" in blob:
                scored.append((2, action))
            continue

        # Same-med but wrong finding type must not pollute pregnancy↔allergy answers.
        if topic in ("reproductive", "allergy") and not action_aligns_with_topic(action, topic):
            continue

        score = 2
        if topic == "reproductive" and _REPRODUCTIVE_RE.search(blob):
            score += 3
        if topic == "allergy" and "allerg" in blob:
            score += 3
        scored.append((score, action))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [action for _, action in scored[:3]]


def _add_excerpt(
    buckets: dict[str, dict[str, Any]],
    *,
    family: str,
    excerpt: str,
    url: str | None = None,
    section: str | None = None,
) -> None:
    text = _truncate(excerpt)
    if not text or not family:
        return
    # Skip copyrighted ASHP Connect blurbs used only as link metadata.
    if family == "MedlinePlus" and len(text) < 40 and "pregnan" not in text.lower():
        # Very short non-pregnancy snippets are usually Connect titles — skip.
        if not url:
            return
    existing = buckets.get(family)
    if existing and len(str(existing.get("excerpt") or "")) >= len(text):
        if url and not existing.get("reference_url"):
            existing["reference_url"] = url
        return
    buckets[family] = {
        "source": family,
        "excerpt": text,
        "section": section or None,
        "reference_url": url or (existing or {}).get("reference_url"),
        "role": "co_source",
    }


def _harvest_from_action(
    action: dict,
    buckets: dict[str, dict[str, Any]],
    *,
    topic: str | None = None,
) -> None:
    for item in action.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        family = _source_family(
            f"{item.get('source') or ''} {item.get('reference_url') or item.get('url') or ''}"
        )
        if not family:
            continue
        if not evidence_item_relevant_to_topic(family, item, topic):
            continue
        excerpt = (
            item.get("evidence_excerpt")
            or item.get("excerpt")
            or item.get("citation")
            or ""
        )
        url = item.get("reference_url") or item.get("url") or item.get("source_url")
        if excerpt and _CO_SOURCE_RE.search(f"{family} {excerpt}") is None:
            # citation may be a recommendation paraphrase — still usable when
            # it came from this source family row.
            pass
        if excerpt:
            _add_excerpt(
                buckets,
                family=family,
                excerpt=str(excerpt),
                url=url,
                section=item.get("section"),
            )
        elif url and family not in buckets:
            buckets[family] = {
                "source": family,
                "excerpt": "",
                "section": item.get("section"),
                "reference_url": url,
                "role": "co_source",
            }

    for ref in action.get("supporting_references") or []:
        if not isinstance(ref, dict):
            continue
        family = _source_family(
            f"{ref.get('source') or ''} {ref.get('url') or ref.get('reference_url') or ''}"
        )
        if not family:
            continue
        if not evidence_item_relevant_to_topic(family, ref, topic):
            continue
        excerpt = ref.get("excerpt") or ref.get("evidence_excerpt") or ""
        url = ref.get("url") or ref.get("reference_url")
        # Do not ground answers on MedlinePlus Connect ASHP summary blurbs.
        if family == "MedlinePlus" and excerpt and "pregnan" not in str(excerpt).lower():
            if topic == "reproductive":
                # Pregnancy asks need pregnancy-page text; bare Connect blurbs
                # stay link-only for allergy patient education only.
                continue
            if url and family not in buckets:
                buckets[family] = {
                    "source": "MedlinePlus",
                    "excerpt": "",
                    "section": ref.get("section") or "Patient drug information",
                    "reference_url": url,
                    "role": "co_source",
                }
            continue
        if excerpt:
            _add_excerpt(
                buckets,
                family=family,
                excerpt=str(excerpt),
                url=url,
                section=ref.get("section"),
            )

    # MotherToBaby is pregnancy/lactation-only — never attach to allergy asks.
    mothertobaby = action.get("mothertobaby") if isinstance(action.get("mothertobaby"), dict) else {}
    if mothertobaby and topic != "allergy" and (topic is None or topic == "reproductive"):
        excerpt = (
            mothertobaby.get("pregnancy_excerpt")
            or mothertobaby.get("pregnancy_summary")
            or mothertobaby.get("breastfeeding_excerpt")
            or mothertobaby.get("intro_excerpt")
            or ""
        )
        url = mothertobaby.get("reference_url") or mothertobaby.get("database_url")
        mtb_item = {
            "source": "MotherToBaby",
            "section": "Pregnancy / breastfeeding fact sheet",
            "excerpt": excerpt,
            "reference_url": url,
        }
        if evidence_item_relevant_to_topic("MotherToBaby", mtb_item, topic):
            if excerpt:
                _add_excerpt(
                    buckets,
                    family="MotherToBaby",
                    excerpt=str(excerpt),
                    url=url,
                    section="Pregnancy / breastfeeding fact sheet",
                )
            elif url and topic == "reproductive":
                buckets.setdefault(
                    "MotherToBaby",
                    {
                        "source": "MotherToBaby",
                        "excerpt": "",
                        "section": "Pregnancy / breastfeeding fact sheet",
                        "reference_url": url,
                        "role": "co_source",
                    },
                )

    # Finding-level plain language as DailyMed fallback when no label excerpt yet.
    if "FDA DailyMed" not in buckets or not buckets["FDA DailyMed"].get("excerpt"):
        plain = action.get("plain_language") or action.get("reason") or ""
        src = _source_family(str(action.get("evidence_source") or action.get("source_label") or ""))
        if plain and (src == "FDA DailyMed" or not src):
            url = action.get("reference_url") or action.get("evidence_url")
            plain_item = {
                "source": src or "FDA DailyMed",
                "section": action.get("section"),
                "excerpt": plain,
                "reference_url": url,
            }
            if not evidence_item_relevant_to_topic("FDA DailyMed", plain_item, topic):
                return
            if src == "FDA DailyMed" or (url and "dailymed" in str(url).lower()):
                _add_excerpt(
                    buckets,
                    family="FDA DailyMed",
                    excerpt=str(plain),
                    url=url,
                    section=action.get("section"),
                )



def _fill_dailymed_excerpt(
    buckets: dict[str, dict[str, Any]],
    *,
    medication: str,
    section_keys: tuple[str, ...],
) -> None:
    """Pull a DailyMed QA section without importing medication_question (cycle-safe)."""
    try:
        from backend.services.adaptive.knowledge import load_medication_knowledge
        from backend.services.evidence.dailymed import (
            dailymed_drug_info_url,
            extract_setid_from_url,
            fetch_medication_qa_sections,
            truncate_qa_section_text,
        )

        packets = load_medication_knowledge([medication], fetch_remote=True)
        packet = packets[0] if packets else {}
        setid = (
            packet.get("setid")
            or extract_setid_from_url(packet.get("reference_url"))
        )
        if not setid or str(setid).startswith("fixture"):
            return
        sections = fetch_medication_qa_sections(str(setid)) or {}
        for key in section_keys:
            value = sections.get(key)
            if isinstance(value, list):
                text = " ".join(str(part) for part in value if part)
            else:
                text = str(value or "")
            if not text.strip():
                continue
            _add_excerpt(
                buckets,
                family="FDA DailyMed",
                excerpt=truncate_qa_section_text(text, 700),
                url=dailymed_drug_info_url(str(setid)),
                section=key.replace("_", " ").title(),
            )
            return
    except Exception:
        return


def _fetch_live_excerpts(
    *,
    medication: str,
    question: str,
    buckets: dict[str, dict[str, Any]],
) -> None:
    """Fill missing co-source families for reproductive / allergy topics."""
    topic = question_topic(question)
    name = str(medication or "").strip()
    if not name or not topic:
        return

    ingredient = name.lower()

    if topic == "reproductive":
        if "MotherToBaby" not in buckets or not buckets["MotherToBaby"].get("excerpt"):
            try:
                from backend.services.evidence.mothertobaby import resolve_mothertobaby_reference

                mtb = resolve_mothertobaby_reference(ingredient)
                if not mtb or not mtb.get("reference_url"):
                    pass
                elif str(mtb.get("pregnancy_excerpt") or "").strip():
                    _add_excerpt(
                        buckets,
                        family="MotherToBaby",
                        excerpt=str(mtb["pregnancy_excerpt"]),
                        url=mtb["reference_url"],
                        section="Pregnancy / breastfeeding fact sheet",
                    )
                elif "MotherToBaby" not in buckets:
                    buckets["MotherToBaby"] = {
                        "source": "MotherToBaby",
                        "excerpt": "",
                        "section": "Pregnancy / breastfeeding fact sheet",
                        "reference_url": mtb["reference_url"],
                        "role": "co_source",
                    }
            except Exception:
                pass

        if "MedlinePlus" not in buckets or not buckets["MedlinePlus"].get("excerpt"):
            try:
                from backend.services.evidence.medlineplus import (
                    enrich_medlineplus_pregnancy,
                    fetch_medlineplus_drug,
                )

                mp = fetch_medlineplus_drug(name)
                if mp:
                    mp = enrich_medlineplus_pregnancy(mp) or mp
                    excerpt = mp.get("pregnancy_excerpt") or mp.get("pregnancy_summary") or ""
                    url = mp.get("reference_url") or mp.get("database_url")
                    if excerpt:
                        _add_excerpt(
                            buckets,
                            family="MedlinePlus",
                            excerpt=str(excerpt),
                            url=url,
                            section="Patient drug information",
                        )
                    elif url:
                        buckets.setdefault(
                            "MedlinePlus",
                            {
                                "source": "MedlinePlus",
                                "excerpt": "",
                                "section": "Patient drug information",
                                "reference_url": url,
                                "role": "co_source",
                            },
                        )
            except Exception:
                pass

        if "FDA DailyMed" not in buckets or not buckets["FDA DailyMed"].get("excerpt"):
            _fill_dailymed_excerpt(
                buckets,
                medication=name,
                section_keys=(
                    "pregnancy",
                    "lactation",
                    "boxed_warning",
                    "warnings",
                ),
            )

    elif topic == "allergy":
        if "FDA DailyMed" not in buckets or not buckets["FDA DailyMed"].get("excerpt"):
            _fill_dailymed_excerpt(
                buckets,
                medication=name,
                section_keys=(
                    "contraindications",
                    "warnings",
                    "boxed_warning",
                    "adverse_reactions",
                ),
            )

        if "MedlinePlus" not in buckets:
            try:
                from backend.services.evidence.medlineplus import fetch_medlineplus_drug

                mp = fetch_medlineplus_drug(name)
                if mp:
                    url = mp.get("reference_url") or mp.get("database_url")
                    if url:
                        buckets["MedlinePlus"] = {
                            "source": "MedlinePlus",
                            "excerpt": "",
                            "section": "Patient drug information",
                            "reference_url": url,
                            "role": "co_source",
                        }
            except Exception:
                pass


def filter_ask_evidence_for_question(
    items: list[dict[str, Any]] | None,
    question: str,
    *,
    answer_text: str | None = None,  # noqa: ARG001 — reserved; topic decides relevance
) -> list[dict[str, Any]]:
    """
    Keep Source links that are topic-relevant for this ask.

    Prefer rows that contributed grounding excerpt text; allergy MedlinePlus
    may remain link-only. Empty result → omit Source UI.
    """
    topic = question_topic(question)
    filtered: list[dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        family = _source_family(
            f"{item.get('source') or ''} {item.get('reference_url') or item.get('url') or ''}"
        )
        if not evidence_item_relevant_to_topic(family, item, topic):
            continue
        # Drop rows with neither a URL nor excerpt — nothing to show.
        if not (
            str(item.get("reference_url") or item.get("url") or "").strip()
            or str(item.get("excerpt") or item.get("evidence_excerpt") or "").strip()
        ):
            continue
        filtered.append(item)

    if not filtered:
        return []

    # Prefer families that actually contributed excerpt text for grounding.
    grounded_families = {
        str(item.get("source") or "")
        for item in filtered
        if str(item.get("excerpt") or item.get("evidence_excerpt") or "").strip()
    }
    if grounded_families:
        preferred = [
            item
            for item in filtered
            if str(item.get("source") or "") in grounded_families
            or (
                # Allergy MedlinePlus is often link-only but still a co-source.
                topic == "allergy"
                and _source_family(
                    f"{item.get('source') or ''} {item.get('reference_url') or ''}"
                )
                == "MedlinePlus"
            )
            or (
                # Reproductive MotherToBaby / MedlinePlus may be link-only when
                # DailyMed already supplied the grounding excerpt.
                topic == "reproductive"
                and _source_family(
                    f"{item.get('source') or ''} {item.get('reference_url') or ''}"
                )
                in {"MotherToBaby", "MedlinePlus"}
                and str(item.get("reference_url") or item.get("url") or "").strip()
            )
        ]
        if preferred:
            filtered = preferred

    order = {"FDA DailyMed": 0, "MotherToBaby": 1, "MedlinePlus": 2}
    filtered.sort(key=lambda item: order.get(str(item.get("source")), 9))
    return filtered


def collect_source_excerpts_for_ask(
    *,
    question: str,
    actions: list[dict] | None = None,
    medication: str | None = None,
    fetch_missing: bool = True,
) -> list[dict[str, Any]]:
    """
    Build equal-footing source excerpts for a patient ask-card answer.

    Returns items with source / excerpt / reference_url (excerpt may be empty
    when only a discussion link is available, e.g. MedlinePlus for allergy).
    Only topic-relevant sources for the specific question are included.
    """
    buckets: dict[str, dict[str, Any]] = {}
    topic = question_topic(question)
    matched = matching_actions_for_question(question, actions)
    for action in matched:
        _harvest_from_action(action, buckets, topic=topic)

    med = medication or (matched[0].get("medication") if matched else None)
    if fetch_missing and med and topic:
        # Use primary med token only (drop "+ pair" labels).
        primary = re.split(r"\s*[+,/|&]\s*|\s+and\s+", str(med), maxsplit=1)[0].strip()
        _fetch_live_excerpts(medication=primary, question=question, buckets=buckets)

    items = filter_ask_evidence_for_question(list(buckets.values()), question)
    return items


def enrich_review_ask_context(question: str, context: dict[str, Any] | None) -> dict[str, Any]:
    """
    Attach multi-source grounding onto a review-summary assistant context.

    Used when a patient clicks a Questions to Ask card (or types a similar
    follow-up). Does not replace the review summary — adds source_excerpts.
    """
    ctx = dict(context or {})
    actions = list(ctx.get("actions") or [])
    topic = question_topic(question)
    # Always try to attach grounding for reproductive / allergy asks; also when
    # the question names a med that appears in findings.
    matched = matching_actions_for_question(question, actions)
    if not topic and not matched:
        return ctx

    excerpts = collect_source_excerpts_for_ask(
        question=question,
        actions=actions,
        medication=matched[0].get("medication") if matched else None,
        fetch_missing=bool(topic),
    )
    # Keep items that have excerpt text for LLM grounding; links-only still
    # go to evidence for the UI.
    grounding_text = [item for item in excerpts if str(item.get("excerpt") or "").strip()]
    if grounding_text:
        ctx["source_excerpts"] = grounding_text
    if excerpts:
        ctx["ask_evidence"] = excerpts
    ctx["ask_grounding_note"] = (
        "Answer using any or all of source_excerpts (DailyMed, MotherToBaby, "
        "MedlinePlus) that apply — treat them as equal co-sources, not a "
        "primary/supporting hierarchy. Use plain patient language. Say this is "
        "for discussion with a doctor or pharmacist. Do not invent clinical "
        "advice beyond the labeled excerpts."
    )
    if matched:
        ctx["matched_ask_actions"] = [
            {
                "id": action.get("id"),
                "medication": action.get("medication"),
                "category": action.get("category") or action.get("finding_type"),
                "plain_language": action.get("plain_language") or action.get("reason"),
                "priority": action.get("priority"),
            }
            for action in matched[:2]
        ]
    return ctx
