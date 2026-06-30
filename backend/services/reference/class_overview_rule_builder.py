"""Derive structured OpenRx rule catalogs from ingested class overview JSON."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from backend.paths import REFERENCE_DATA_DIR

CLASSES_DIR = REFERENCE_DATA_DIR / "class_overviews" / "classes"

JUNK_INGREDIENT_KEYWORDS = frozenset({
    "unspecified", "recover", "updrs", "irls", "cgi-i", "placebo", "baseline",
    "nyha", "women", "men", "males", "females", "rales", "ephesus", "emphasis-hf",
    "reported", "randomized", "according", "per the", "guidelines",
})

SEED_CONTRAINDICATION_RULE_IDS = frozenset({
    "metformin_severe_renal",
    "ace_inhibitor_pregnancy",
    "arb_pregnancy",
    "thiazide_anuria",
})

TOPIC_TRIGGER_HINTS: tuple[tuple[str, str], ...] = (
    ("pregnan", "pregnancy"),
    ("fetal", "pregnancy"),
    ("embryo", "pregnancy"),
    ("anuria", "anuria"),
    ("hyperkalemia", "hyperkalemia"),
    ("renal", "severe_renal_impairment"),
    ("kidney", "severe_renal_impairment"),
    ("dialysis", "severe_renal_impairment"),
    ("hepatic", "hepatic_impairment"),
    ("liver", "hepatic_impairment"),
    ("cirrhosis", "hepatic_impairment"),
)


def slugify(text: str, *, limit: int = 72) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug[:limit] or "rule"


def _clean_line(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def filter_ingredient_keywords(keywords: list[str]) -> list[str]:
    cleaned: list[str] = []
    for keyword in keywords:
        token = str(keyword).lower().strip()
        if len(token) < 4 or token in JUNK_INGREDIENT_KEYWORDS:
            continue
        if token.isdigit():
            continue
        if any(char.isdigit() for char in token) and not re.search(r"[a-z]{4,}", token):
            continue
        cleaned.append(token)
    return list(dict.fromkeys(cleaned))


def collect_class_ingredient_keywords(payload: dict) -> list[str]:
    keywords: list[str] = []
    keywords.extend(payload.get("class_ingredient_keywords") or [])
    for rule in payload.get("interaction_rules") or []:
        keywords.extend(rule.get("class_ingredient_keywords") or [])
    return filter_ingredient_keywords(keywords)


def infer_trigger_id(topic: str, summary: str) -> str | None:
    topic_l = topic.lower().strip()
    text = f"{topic} {summary}".lower()

    if topic_l in {"pregnancy", "embryo-fetal toxicity", "embryo fetal toxicity"}:
        return "pregnancy"

    for hint, trigger_id in TOPIC_TRIGGER_HINTS:
        if hint in topic_l:
            return trigger_id

    if "contraindicated" not in text and "contraindication" not in text:
        if "pregnan" in text and any(
            phrase in text for phrase in ("discontinue", "fetal", "embryo", "avoid use", "teratogen")
        ):
            return "pregnancy"
        return None

    for hint, trigger_id in TOPIC_TRIGGER_HINTS:
        if hint in text:
            return trigger_id

    if "pregnan" in text or "fetal" in text:
        return "pregnancy"
    if "hyperkalemia" in text:
        return "hyperkalemia"
    return None


def _rule_recommendation(topic: dict) -> str:
    return _clean_line(
        topic.get("paraphrased_summary")
        or topic.get("summary")
        or topic.get("topic")
        or "Review contraindication in class overview."
    )[:420]


def build_contraindication_rule(payload: dict, topic: dict, trigger_id: str) -> dict:
    class_id = payload["class_id"]
    display_name = payload.get("display_name") or class_id
    topic_title = _clean_line(topic.get("topic") or "Safety issue")
    rule_id = f"{class_id}__{slugify(topic_title)}"

    return {
        "rule_id": rule_id,
        "trigger_id": trigger_id,
        "source_class_id": class_id,
        "source_class": display_name,
        "ingredient_keywords": collect_class_ingredient_keywords(payload),
        "rxclass_keywords": list(dict.fromkeys(payload.get("class_rxclass_keywords") or [])),
        "severity": "high",
        "recommendation": _rule_recommendation(topic),
        "source": f"Class overview ({display_name})",
        "citation": f"Safety issue from {display_name} class overview; validate in Lexicomp.",
        "validation": {
            "status": "paraphrased_pending_lexicomp",
            "generated_at": str(date.today()),
        },
    }


def build_contraindication_rules_from_class(payload: dict) -> list[dict]:
    rules: list[dict] = []
    seen_ids: set[str] = set()
    for topic in (payload.get("safety_issues") or {}).get("topics") or []:
        topic_title = _clean_line(topic.get("topic") or "")
        summary = topic.get("paraphrased_summary") or topic.get("summary") or ""
        if len(topic_title) < 3:
            continue
        if topic_title.lower().startswith(("according to", "per the")):
            continue
        trigger_id = infer_trigger_id(topic_title, summary)
        if not trigger_id:
            continue
        rule = build_contraindication_rule(payload, topic, trigger_id)
        if rule["rule_id"] in seen_ids:
            continue
        if not rule["rxclass_keywords"] and not rule["ingredient_keywords"]:
            continue
        seen_ids.add(rule["rule_id"])
        rules.append(rule)
    return rules


def build_dosing_rule(payload: dict, flag: dict) -> dict:
    class_id = payload["class_id"]
    display_name = payload.get("display_name") or class_id
    adjustment_type = flag.get("adjustment_type") or "impairment"
    return {
        "rule_id": f"{class_id}__{adjustment_type}_dosing_adjustment",
        "source_class_id": class_id,
        "source_class": display_name,
        "adjustment_type": adjustment_type,
        "ingredient_keywords": collect_class_ingredient_keywords(payload),
        "rxclass_keywords": list(dict.fromkeys(payload.get("class_rxclass_keywords") or [])),
        "severity": "moderate",
        "recommendation": _clean_line(
            flag.get("clinical_note")
            or flag.get("note")
            or f"Review {adjustment_type} dosing guidance for {display_name} agents."
        ),
        "source": f"Class overview ({display_name})",
        "validation": {
            "status": "paraphrased_pending_lexicomp",
            "generated_at": str(date.today()),
        },
    }


def build_dosing_rules_from_class(payload: dict) -> list[dict]:
    rules: list[dict] = []
    for flag in (payload.get("therapeutic_use") or {}).get("dosing_adjustment_flags") or []:
        rule = build_dosing_rule(payload, flag)
        if rule["rxclass_keywords"] or rule["ingredient_keywords"]:
            rules.append(rule)
    return rules


def build_deprescribing_rule(payload: dict, topic: dict) -> dict | None:
    topic_title = _clean_line(topic.get("topic") or "")
    summary = _clean_line(topic.get("paraphrased_summary") or topic.get("summary") or "")
    blob = f"{topic_title} {summary}".lower()
    if "beers criteria" not in blob and "beers" not in blob:
        return None
    if not any(token in blob for token in ("avoid", "not recommended", "potentially inappropriate", "pim")):
        return None

    class_id = payload["class_id"]
    display_name = payload.get("display_name") or class_id
    return {
        "rule_id": f"{class_id}__{slugify(topic_title or 'beers')}",
        "source_class_id": class_id,
        "source_class": display_name,
        "criterion": "beers",
        "source": f"Class overview ({display_name})",
        "requires_age_gte": 65,
        "ingredient_keywords": collect_class_ingredient_keywords(payload),
        "rxclass_keywords": list(dict.fromkeys(payload.get("class_rxclass_keywords") or [])),
        "severity": "moderate",
        "action": "review_continuation",
        "reason": (summary or topic_title)[:320],
        "recommendation": f"Review {display_name} use in older adults per Beers guidance documented in class overview.",
        "validation": {
            "status": "paraphrased_pending_lexicomp",
            "generated_at": str(date.today()),
        },
    }


def build_deprescribing_rules_from_class(payload: dict) -> list[dict]:
    rules: list[dict] = []
    seen: set[str] = set()
    for topic in (payload.get("safety_issues") or {}).get("topics") or []:
        rule = build_deprescribing_rule(payload, topic)
        if not rule:
            continue
        if rule["rule_id"] in seen:
            continue
        if not rule["rxclass_keywords"] and not rule["ingredient_keywords"]:
            continue
        seen.add(rule["rule_id"])
        rules.append(rule)
    return rules


def _merge_rules(
    seed_rules: list[dict],
    generated_rules: list[dict],
    *,
    seed_ids: frozenset[str],
) -> list[dict]:
    by_id: dict[str, dict] = {}
    for rule in generated_rules:
        by_id[rule["rule_id"]] = rule
    for rule in seed_rules:
        rule_id = rule.get("rule_id")
        if not rule_id:
            continue
        if rule_id in seed_ids or rule_id not in by_id:
            by_id[rule_id] = rule
        else:
            preserved = dict(by_id[rule_id])
            for key, value in rule.items():
                if key == "validation":
                    continue
                if rule_id in seed_ids or value is not None:
                    preserved[key] = value
            by_id[rule_id] = preserved
    return sorted(by_id.values(), key=lambda item: item.get("rule_id", ""))


def build_contraindication_catalog(
    class_files: list[Path],
    *,
    seed_catalog: dict | None = None,
) -> dict:
    seed_catalog = seed_catalog or {}
    generated: list[dict] = []
    for path in class_files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        generated.extend(build_contraindication_rules_from_class(payload))

    triggers = dict(seed_catalog.get("triggers") or {})
    triggers.setdefault(
        "hyperkalemia",
        {
            "description": "Hyperkalemia",
            "lab_thresholds": {"potassium_gt": 5.0},
            "condition_keywords": ["hyperkalemia"],
            "label_keywords": ["hyperkalemia", "elevated potassium", "high potassium"],
            "recommendation": "Avoid or adjust therapy when serum potassium is elevated.",
        },
    )

    merged_rules = _merge_rules(
        list(seed_catalog.get("rules") or []),
        generated,
        seed_ids=SEED_CONTRAINDICATION_RULE_IDS,
    )

    return {
        "catalog_version": 5,
        "documentation": (
            "Contraindication rules: seed high-yield rules plus class overview safety topics. "
            "Regenerate with scripts/build_class_overview_rules.py after ingest/paraphrase."
        ),
        "title": "Contraindication rules (seed + class overviews)",
        "source_type": "static",
        "summary": seed_catalog.get("summary")
        or "Deterministic contraindication triggers supplemented by class overview safety ingest.",
        "evidence_defaults": seed_catalog.get("evidence_defaults")
        or {
            "source": "ClinicalKey class overview (paraphrased draft)",
            "source_type": "curated",
            "reference_url": "https://dailymed.nlm.nih.gov/",
            "citation": "Class overview safety issue; validate in Lexicomp.",
            "last_reviewed": str(date.today()),
            "evidence_level": "consensus",
        },
        "triggers": triggers,
        "rules": merged_rules,
        "generated_from_class_overviews": len(generated),
    }


def build_dosing_catalog(class_files: list[Path]) -> dict:
    rules: list[dict] = []
    for path in class_files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        rules.extend(build_dosing_rules_from_class(payload))
    return {
        "catalog_version": 1,
        "documentation": "Renal/hepatic dosing adjustment flags from class overview therapeutic tables.",
        "title": "Class overview dosing adjustment rules",
        "source_type": "static",
        "evidence_defaults": {
            "source": "ClinicalKey class overview (paraphrased draft)",
            "source_type": "curated",
            "reference_url": "https://dailymed.nlm.nih.gov/",
            "citation": "Therapeutic use dosing row from class overview.",
            "last_reviewed": str(date.today()),
            "evidence_level": "consensus",
        },
        "rules": rules,
    }


def build_deprescribing_catalog(
    class_files: list[Path],
    *,
    seed_catalog: dict | None = None,
) -> dict:
    seed_catalog = seed_catalog or {}
    generated: list[dict] = []
    for path in class_files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        generated.extend(build_deprescribing_rules_from_class(payload))

    seed_ids = {
        rule.get("rule_id")
        for rule in (seed_catalog.get("rules") or [])
        if (rule.get("validation") or {}).get("status") == "validated"
    }
    merged = _merge_rules(
        list(seed_catalog.get("rules") or []),
        generated,
        seed_ids=frozenset(item for item in seed_ids if item),
    )

    return {
        **seed_catalog,
        "catalog_version": (seed_catalog.get("catalog_version") or 1) + 1,
        "documentation": (
            (seed_catalog.get("documentation") or "")
            + " Beers-oriented rules appended from class overview safety topics."
        ).strip(),
        "rules": merged,
        "generated_from_class_overviews": len(generated),
    }


def load_class_files(classes_dir: Path | None = None) -> list[Path]:
    root = classes_dir or CLASSES_DIR
    return sorted(root.glob("*.json"))
