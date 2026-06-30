#!/usr/bin/env python3
"""Paraphrase ingested ClinicalKey class-overview rules into original OpenRx wording."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from backend.paths import REFERENCE_DATA_DIR
from backend.services.safety.class_overview_interaction_loader import (
    is_boilerplate_text,
    load_class_overview_interaction_pairs,
    match_safety_paraphrase_row,
)

load_dotenv()

CLASSES_DIR = REFERENCE_DATA_DIR / "class_overviews" / "classes"
CONSOLIDATED_PATH = REFERENCE_DATA_DIR / "class_overviews" / "class_overview_interactions.json"
MANIFEST_PATH = REFERENCE_DATA_DIR / "class_overviews" / "manifest.json"

BATCH_SIZE = 8
SAFETY_TOPIC_BATCH_SIZE = 6


def _build_consolidated(class_files: list[Path]) -> dict:
    _ = class_files
    rules = list(load_class_overview_interaction_pairs())

    return {
        "catalog_version": 2,
        "documentation": (
            "Interaction rules derived from local ClinicalKey Drug Class Overview PDFs. "
            "Text paraphrased for OpenRx; validate severity and management in Lexicomp/UpToDate."
        ),
        "title": "Class overview interaction rules (ClinicalKey ingest)",
        "source_type": "static",
        "evidence_defaults": {
            "source": "Pharmacist-curated class overview (paraphrased)",
            "source_type": "curated",
            "reference_url": "https://dailymed.nlm.nih.gov/",
            "citation": "Paraphrased from ClinicalKey class overview; validate in Lexicomp.",
            "last_reviewed": str(date.today()),
            "evidence_level": "consensus",
        },
        "pairs": rules,
    }


def _heuristic_paraphrase(rule: dict, class_name: str) -> dict:
    topic = (rule.get("topic") or "Drug interaction").strip()
    severity = rule.get("severity", "moderate")
    partners = rule.get("partner_ingredient_keywords") or []
    partner_classes = rule.get("partner_rxclass_keywords") or []
    draft = (rule.get("clinical_effect") or "").lower()

    partner_hint = ", ".join(partners[:4]) if partners else ", ".join(partner_classes[:3])
    if not partner_hint:
        partner_hint = "interacting agents"

    mechanism = f"{class_name} may interact with {partner_hint} through additive or opposing pharmacologic effects."
    if topic.lower() in class_name.lower() or topic.lower().replace(" ", "") in class_name.lower().replace(" ", ""):
        mechanism = f"{class_name} may interact with {partner_hint} through altered absorption, metabolism, or elimination."

    if "potassium" in topic.lower() or "potassium" in draft:
        clinical_effect = (
            f"Combined use with {partner_hint} can increase serum potassium, "
            "with higher risk when renal function is reduced."
        )
    elif "cyp" in topic.lower() or "cytochrome" in topic.lower():
        clinical_effect = (
            f"Enzyme-mediated metabolism of {class_name} agents may be altered by {partner_hint}, "
            "changing drug exposure and toxicity risk."
        )
    elif "cns depressant" in topic.lower() or "sedation" in draft:
        clinical_effect = (
            f"Concurrent {partner_hint} can increase sedation, psychomotor impairment, "
            "and respiratory depression risk."
        )
    elif "bleed" in draft or "anticoagulant" in draft or "antiplatelet" in draft:
        clinical_effect = (
            f"Combined effects on hemostasis with {partner_hint} increase bleeding risk."
        )
    elif "raas" in topic.lower() or "ace inhibitor" in draft and "arb" in draft:
        clinical_effect = (
            "Dual blockade of the renin-angiotensin-aldosterone system increases risks of "
            "hyperkalemia, hypotension, and acute kidney injury without proven benefit."
        )
    elif "nsaid" in draft or "nonsteroidal" in draft:
        clinical_effect = (
            f"NSAIDs such as {partner_hint} may reduce therapeutic effect and worsen renal function "
            f"or blood pressure control with {class_name}."
        )
    elif "qt" in draft:
        clinical_effect = "Combined use may prolong the QT interval and increase arrhythmia risk."
    elif "serotonin" in draft:
        clinical_effect = "Combined serotonergic activity may precipitate serotonin syndrome."
    else:
        clinical_effect = (
            f"Concurrent use with {partner_hint} may alter efficacy or toxicity of {class_name} therapy."
        )

    if severity == "high" or "contraindicated" in draft:
        management = (
            "Avoid the combination when possible; if both agents are required, monitor closely "
            "and adjust therapy based on clinical response and labs."
        )
    elif "monitor" in draft:
        management = "Monitor clinically relevant labs, vitals, and symptoms if combination therapy continues."
    elif "reduce" in draft or "dose" in draft:
        management = "Consider dose reduction and enhanced monitoring when initiating or changing either agent."
    elif "caution" in draft:
        management = "Use with caution; reassess risk-benefit and monitor for expected adverse effects."
    else:
        management = "Review the need for concurrent therapy and monitor for interaction-related adverse effects."

    return {
        "mechanism": mechanism[:280],
        "clinical_effect": clinical_effect[:320],
        "management": management[:280],
    }


def _groq_paraphrase_batch(class_name: str, rules: list[dict]) -> list[dict]:
    from groq import Groq

    client = Groq(api_key=os.environ["GROQ_API_KEY"])
    payload = [
        {
            "rule_id": rule["rule_id"],
            "topic": rule.get("topic"),
            "severity": rule.get("severity"),
            "severity_lexicomp": rule.get("severity_lexicomp"),
            "partner_drugs": rule.get("partner_ingredient_keywords") or [],
            "partner_classes": rule.get("partner_rxclass_keywords") or [],
            "source_notes": (rule.get("clinical_effect") or "")[:600],
        }
        for rule in rules
    ]
    prompt = (
        f"Drug class: {class_name}\n\n"
        f"Rules to rewrite:\n{json.dumps(payload, indent=2)}\n\n"
        "For each rule, write ORIGINAL concise clinical pharmacist language. "
        "Do NOT copy source_notes verbatim. Preserve clinical meaning and severity. "
        "Do NOT use generic templates like 'may alter efficacy or toxicity' or "
        "'combined effects on hemostasis'. Name the specific clinical consequence.\n"
        "Return JSON object with key 'rules' containing array of objects. "
        "Each object: rule_id, mechanism (1 sentence), "
        "clinical_effect (1-2 sentences), management (1-2 actionable sentences)."
    )
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {
                "role": "system",
                "content": (
                    "You paraphrase drug interaction rules for a clinical decision support system. "
                    "Return ONLY valid JSON with a 'rules' array."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        response_format={"type": "json_object"},
    )
    raw = response.choices[0].message.content or "{}"
    parsed = json.loads(raw)
    if isinstance(parsed, dict):
        for key in ("rules", "results", "items"):
            if key in parsed and isinstance(parsed[key], list):
                return parsed[key]
        if len(parsed) == 1:
            only = next(iter(parsed.values()))
            if isinstance(only, list):
                return only
    if isinstance(parsed, list):
        return parsed
    raise ValueError("Groq response did not contain a rules array")


def _groq_paraphrase_safety_batch(class_name: str, payload: list[dict]) -> list[dict]:
    from groq import Groq

    client = Groq(api_key=os.environ["GROQ_API_KEY"])
    prompt = (
        f"Drug class: {class_name}\n\n"
        f"Safety topics to rewrite:\n{json.dumps(payload, indent=2)}\n\n"
        "For each topic, write original paraphrased clinical pharmacist language. "
        "Do NOT copy source_notes verbatim. Preserve clinical meaning. "
        "Name specific drugs, risks, and monitoring when present in source_notes. "
        "Do NOT use generic templates like 'may alter efficacy or toxicity' or "
        "'combined effects on hemostasis'.\n"
        "Return JSON: {\"topics\": [{\"topic_index\": 0, \"paraphrased_summary\": \"...\"}]}. "
        "Echo topic_index exactly from the input payload."
    )
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {
                "role": "system",
                "content": "Return ONLY valid JSON with a topics array.",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        response_format={"type": "json_object"},
    )
    parsed = json.loads(response.choices[0].message.content or "{}")
    rows = parsed.get("topics") or parsed.get("results") or []
    if not isinstance(rows, list):
        raise ValueError("Groq response did not contain a topics array")
    return rows


def _keep_better_text(previous: str | None, candidate: str | None) -> str:
    previous = (previous or "").strip()
    candidate = (candidate or "").strip()
    if not candidate:
        return previous
    if not previous:
        return candidate
    if is_boilerplate_text(candidate) and not is_boilerplate_text(previous):
        return previous
    if is_boilerplate_text(candidate) and is_boilerplate_text(previous) and len(previous) > len(candidate):
        return previous
    return candidate


def _apply_paraphrase_fields(rule: dict, item: dict) -> None:
    rule["mechanism"] = _keep_better_text(rule.get("mechanism"), item.get("mechanism") or rule.get("topic"))
    rule["clinical_effect"] = _keep_better_text(rule.get("clinical_effect"), item.get("clinical_effect"))
    rule["management"] = _keep_better_text(rule.get("management"), item.get("management"))


def _needs_safety_paraphrase(topic: dict) -> bool:
    summary = (topic.get("summary") or "").strip()
    if len(summary) < 80:
        return False
    existing = (topic.get("paraphrased_summary") or "").strip()
    return not existing or is_boilerplate_text(existing)


def _infer_safety_risk_label(topic_title: str, summary_lower: str) -> str:
    title = topic_title.lower()
    if any(token in title or token in summary_lower for token in ("bleed", "coagul", "hemorrhag")):
        return "bleeding complications"
    if any(token in title or token in summary_lower for token in ("renal", "kidney", "nephro")):
        return "renal adverse effects"
    if any(token in title or token in summary_lower for token in ("hepat", "liver")):
        return "hepatic adverse effects"
    if "cardiovascular" in title or "cardiac" in title or "myocardial" in summary_lower:
        return "cardiovascular adverse effects"
    if "serotonin" in title or "serotonin" in summary_lower:
        return "serotonin-related toxicity"
    if "pregnancy" in title or "lactation" in title or "fetal" in summary_lower:
        return "fetal or neonatal harm"
    if "hypotension" in summary_lower or "blood pressure" in summary_lower:
        return "hypotension or blood pressure changes"
    if "hyperkalemia" in summary_lower or "potassium" in summary_lower:
        return "hyperkalemia"
    return "clinically significant adverse effects"


def _heuristic_safety_paraphrase(topic: dict, class_name: str) -> str:
    """Build a specific safety summary from structured cues — not generic interaction boilerplate."""
    summary = (topic.get("summary") or "").strip()
    title = (topic.get("topic") or "Safety issue").strip()
    if len(summary) < 80:
        return ""

    lower = summary.lower()
    partners: list[str] = []
    for hint in (
        "warfarin",
        "anticoagulant",
        "antiplatelet",
        "aspirin",
        "ssri",
        "snri",
        "ace inhibitor",
        "arb",
        "lithium",
        "methotrexate",
        "digoxin",
        "statin",
        "potassium",
        "alcohol",
        "opioid",
        "benzodiazepine",
        "cyclosporine",
        "tacrolimus",
        "diuretic",
    ):
        if hint in lower:
            partners.append(hint)

    partner_text = ", ".join(dict.fromkeys(partners[:6])) if partners else "concomitant interacting drugs"
    risk = _infer_safety_risk_label(title, lower)

    if any(token in lower for token in ("gastrointestinal", " gi ", "ulcer", "perforation")):
        monitor = "Monitor for GI bleeding, ulceration, perforation, and anemia symptoms."
    elif "monitor" in lower and "sign" in lower:
        monitor = "Monitor for clinical warning signs and counsel patients on when to seek urgent care."
    elif "monitor" in lower:
        monitor = "Monitor clinically with appropriate labs, vitals, and symptom review."
    elif "avoid" in lower or "contraind" in lower:
        monitor = "Avoid or limit use when risk outweighs benefit; select safer alternatives when possible."
    else:
        monitor = "Reassess risk-benefit if combination therapy is continued."

    text = (
        f"{class_name}: {title}. Concurrent use with {partner_text} may increase "
        f"the risk of {risk}. {monitor}"
    )
    text = " ".join(text.split())
    if len(text) < 80 or is_boilerplate_text(text):
        return ""
    return text[:400]


def _apply_safety_paraphrase(topic: dict, class_name: str, text: str) -> bool:
    text = (text or "").strip()
    if len(text) < 80 or is_boilerplate_text(text):
        return False
    topic["paraphrased_summary"] = text[:400] + ("..." if len(text) > 400 else "")
    return True


def _paraphrase_safety_topics(data: dict, class_name: str, *, use_groq: bool) -> tuple[int, list[str]]:
    topics = (data.get("safety_issues") or {}).get("topics") or []
    pending = [topic for topic in topics if _needs_safety_paraphrase(topic)]
    if not pending:
        return 0, []

    errors: list[str] = []
    updated = 0

    if not use_groq:
        for topic in pending:
            text = _heuristic_safety_paraphrase(topic, class_name)
            if _apply_safety_paraphrase(topic, class_name, text):
                updated += 1
            else:
                errors.append(f"{class_name} heuristic failed for: {topic.get('topic')}")
        return updated, errors

    for chunk_start in range(0, len(pending), SAFETY_TOPIC_BATCH_SIZE):
        batch = pending[chunk_start : chunk_start + SAFETY_TOPIC_BATCH_SIZE]
        payload = [
            {
                "topic_index": chunk_start + index,
                "topic": topic.get("topic"),
                "source_notes": (topic.get("summary") or "")[:700],
            }
            for index, topic in enumerate(batch)
        ]
        rows: list[dict] = []
        try:
            rows = _groq_paraphrase_safety_batch(class_name, payload)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{class_name} safety batch @{chunk_start}: {exc}")

        for index, topic in enumerate(batch):
            global_index = chunk_start + index
            text = ""
            if rows:
                row = next(
                    (
                        candidate
                        for candidate in rows
                        if match_safety_paraphrase_row(batch, index, global_index, candidate)
                    ),
                    None,
                )
                if row is None:
                    errors.append(
                        f"{class_name} no Groq match for topic_index {global_index}: {topic.get('topic')}"
                    )
                else:
                    text = (row.get("paraphrased_summary") or "").strip()
                    if text and is_boilerplate_text(text):
                        errors.append(
                            f"{class_name} rejected boilerplate for topic_index {global_index}: {topic.get('topic')}"
                        )
                        text = ""

            if not text:
                text = _heuristic_safety_paraphrase(topic, class_name)

            if _apply_safety_paraphrase(topic, class_name, text):
                updated += 1
            else:
                errors.append(f"{class_name} no usable paraphrase for: {topic.get('topic')}")

    return updated, errors


def paraphrase_class(
    path: Path,
    *,
    use_groq: bool,
    safety_only: bool = False,
) -> dict[str, int | list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    class_name = data.get("display_name") or path.stem
    rules = data.get("interaction_rules") or []
    interaction_count = 0

    if rules and not safety_only:
        paraphrased_by_id: dict[str, dict] = {}

        if use_groq:
            for start in range(0, len(rules), BATCH_SIZE):
                batch = rules[start : start + BATCH_SIZE]
                try:
                    results = _groq_paraphrase_batch(class_name, batch)
                    for item in results:
                        if item.get("rule_id"):
                            paraphrased_by_id[item["rule_id"]] = item
                except Exception as exc:  # noqa: BLE001
                    print(f"  {path.stem}: Groq batch failed ({exc}); keeping prior text where possible")
                    for rule in batch:
                        paraphrased_by_id[rule["rule_id"]] = _heuristic_paraphrase(rule, class_name)
        else:
            for rule in rules:
                paraphrased_by_id[rule["rule_id"]] = _heuristic_paraphrase(rule, class_name)

        for rule in rules:
            val = dict(rule.get("validation") or {})
            if val.get("status") == "validated":
                continue
            item = paraphrased_by_id.get(rule["rule_id"]) or _heuristic_paraphrase(rule, class_name)
            _apply_paraphrase_fields(rule, item)
            validation = dict(rule.get("validation") or {})
            validation["status"] = "paraphrased_pending_lexicomp"
            validation["paraphrased_at"] = str(date.today())
            rule["validation"] = validation
            interaction_count += 1

    safety_count, safety_errors = _paraphrase_safety_topics(data, class_name, use_groq=use_groq)

    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "interactions": interaction_count,
        "safety_topics": safety_count,
        "errors": safety_errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--heuristic-only", action="store_true", help="Skip Groq; use template paraphrase")
    parser.add_argument(
        "--safety-only",
        action="store_true",
        help="Only paraphrase safety_issues topics (skip interaction_rules)",
    )
    args = parser.parse_args()

    if not CLASSES_DIR.is_dir():
        print(f"Missing classes dir: {CLASSES_DIR}", file=sys.stderr)
        return 1

    use_groq = bool(os.environ.get("GROQ_API_KEY")) and not args.heuristic_only
    if not use_groq:
        print("Using heuristic paraphrase (set GROQ_API_KEY for LLM paraphrase).")

    class_files = sorted(CLASSES_DIR.glob("*.json"))
    total_interactions = 0
    total_safety = 0
    all_errors: list[str] = []
    for path in class_files:
        result = paraphrase_class(path, use_groq=use_groq, safety_only=args.safety_only)
        total_interactions += int(result["interactions"])
        total_safety += int(result["safety_topics"])
        errors = result["errors"]
        if isinstance(errors, list):
            all_errors.extend(errors)
        print(
            f"  {path.stem}: {result['interactions']} interaction rules, "
            f"{result['safety_topics']} safety topics"
        )

    load_class_overview_interaction_pairs.cache_clear()
    CONSOLIDATED_PATH.write_text(
        json.dumps(_build_consolidated(class_files), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest["paraphrased_at"] = str(date.today())
        manifest["paraphrase_mode"] = "groq" if use_groq else "heuristic"
        if args.safety_only:
            manifest["paraphrase_scope"] = "safety_topics_only"
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Paraphrased {total_interactions} interaction rules and {total_safety} safety topics.")
    if all_errors:
        print(f"Safety paraphrase warnings/errors ({len(all_errors)}):", file=sys.stderr)
        for message in all_errors[:25]:
            print(f"  - {message}", file=sys.stderr)
        if len(all_errors) > 25:
            print(f"  ... and {len(all_errors) - 25} more", file=sys.stderr)
    print(f"Updated {CONSOLIDATED_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
