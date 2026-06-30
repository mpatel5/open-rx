"""Load pair-specific interaction rules from per-class ClinicalKey overview JSON.

Uses paraphrased class monograph content already in-repo (not verbatim ClinicalKey text).
Boilerplate heuristic paraphrases and PDF-ingest noise are filtered at load time.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from backend.paths import REFERENCE_DATA_DIR

CLASSES_DIR = REFERENCE_DATA_DIR / "class_overviews" / "classes"

KNOWN_PARTNER_INGREDIENTS = frozenset({
    "warfarin", "aspirin", "ibuprofen", "naproxen", "lisinopril", "losartan",
    "spironolactone", "eplerenone", "amiloride", "triamterene", "metformin",
    "simvastatin", "atorvastatin", "amlodipine", "omeprazole", "fluconazole",
    "clarithromycin", "ciprofloxacin", "cimetidine", "amiodarone", "lithium",
    "digoxin", "trimethoprim", "sulfamethoxazole", "aliskiren", "everolimus",
    "sirolimus", "temsirolimus", "drospirenone", "cyclosporine", "metoclopramide",
    "droperidol", "linezolid", "methylene blue", "apixaban", "rivaroxaban",
    "dabigatran", "edoxaban", "clopidogrel", "potassium", "ramipril", "valsartan",
    "enalapril", "cabergoline", "bromocriptine", "pramipexole", "ropinirole",
    "rotigotine", "apomorphine", "diltiazem", "verapamil", "nifedipine",
    "felodipine", "carvedilol", "metoprolol", "methotrexate", "colchicine",
    "allopurinol", "glipizide", "glyburide", "empagliflozin", "dapagliflozin",
    "celecoxib", "diclofenac", "ketoconazole", "itraconazole", "voriconazole",
    "pantoprazole", "rabeprazole", "lansoprazole", "sertraline", "fluoxetine",
    "paroxetine", "duloxetine", "venlafaxine", "tramadol", "morphine", "oxycodone",
    "hydrocodone", "fentanyl", "prednisone", "dexamethasone", "tacrolimus",
    "sirolimus", "gentamicin", "vancomycin", "heparin", "enoxaparin",
})

NOISE_INGREDIENT_KEYWORDS = frozenset({
    "years", "mean", "ssris", "snris", "nsaids", "raps", "traps", "unspecified",
    "cyp450", "p-gp", "vkorc1", "lmwh", "non-dhps", "psvt", "heartburn", "agep",
    "jnc-vii", "gerd", "allhat", "pcns", "mssa", "msse", "cdad", "idsa", "nice",
    "lower", "acute", "cabg", "dress", "crcl", "stemi", "suppl", "concern",
    "hoboken", "estranes", "gonanes", "pmdd", "chcs", "pcos", "serms", "fibroids",
    "recover", "updrs", "irls", "cgi-i", "placebo", "baseline", "neutropenia",
    "thrombocytopenia", "cyp3a4", "eacts", "meta-analyses", "usual", "weight",
})

BOILERPLATE_PATTERNS = (
    re.compile(r"combined effects on hemostasis with", re.I),
    re.compile(r"partners may have additive or opposing pharmacologic effects", re.I),
    re.compile(r"may interact with .+ through additive or opposing", re.I),
    re.compile(r"may interact with .+ through altered absorption, metabolism, or elimination", re.I),
    re.compile(r"concurrent use with .+ may alter efficacy or toxicity of .+ therapy", re.I),
    re.compile(r"concurrent use with .+ may alter efficacy or toxicity", re.I),
    re.compile(r"review the need for concurrent therapy and monitor for interaction-related adverse effects\.?$", re.I),
    re.compile(r"^significantly reduced risk of symptomatic", re.I),
    re.compile(r"^significantly increased risk of clinically relevant bleeding compared", re.I),
)


def normalize_topic_key(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _topic_title_overlap(left: str | None, right: str | None) -> bool:
    left_tokens = set(normalize_topic_key(left).split())
    right_tokens = set(normalize_topic_key(right).split())
    if not left_tokens or not right_tokens:
        return False
    overlap = len(left_tokens & right_tokens) / min(len(left_tokens), len(right_tokens))
    return overlap >= 0.6


def match_safety_paraphrase_row(
    batch: list[dict],
    batch_index: int,
    global_index: int,
    row: dict,
) -> bool:
    """Match Groq safety-topic output by stable index or fuzzy topic title."""
    row_index = row.get("topic_index")
    if row_index is not None:
        try:
            if int(row_index) == global_index:
                return True
        except (TypeError, ValueError):
            pass

    expected = batch[batch_index].get("topic")
    row_title = row.get("topic_id") or row.get("topic")
    if _topic_title_overlap(expected, row_title):
        return True

    expected_key = normalize_topic_key(expected)
    row_key = normalize_topic_key(row_title)
    if not expected_key or not row_key:
        return False
    return row_key == expected_key or row_key in expected_key or expected_key in row_key


SAFETY_PARTNER_HINTS = (
    ("warfarin", {"warfarin"}, {"anticoagulant", "vitamin k antagonist"}),
    ("anticoagulant", set(), {"anticoagulant", "vitamin k antagonist"}),
    ("antiplatelet", set(), {"antiplatelet", "platelet aggregation inhibitor"}),
    ("aspirin", {"aspirin"}, {"antiplatelet", "platelet aggregation inhibitor"}),
    ("ssri", set(), {"selective serotonin reuptake inhibitor"}),
    ("snri", set(), {"serotonin norepinephrine reuptake inhibitor"}),
    ("ace inhibitor", set(), {"ace inhibitor", "angiotensin converting enzyme inhibitor"}),
    ("arb", set(), {"angiotensin receptor blocker", "angiotensin ii receptor antagonist"}),
    ("statin", set(), {"hmg-coa reductase inhibitor", "statin"}),
    ("beta-blocker", set(), {"beta-adrenergic blocker", "beta blocker"}),
    ("digoxin", {"digoxin"}, {"digoxin"}),
    ("lithium", {"lithium"}, {"lithium"}),
    ("methotrexate", {"methotrexate"}, set()),
    ("cyclosporine", {"cyclosporine"}, set()),
)


_ANTIRETROVIRAL_TOKENS = frozenset({
    "atazanavir", "delavirdine", "nelfinavir", "indinavir", "saquinavir", "antiretroviral",
})


def _clinical_partner_consistency(rule: dict) -> bool:
    """Reject rules where partner keywords do not match the clinical topic."""
    clinical = " ".join([
        rule.get("clinical_effect") or "",
        rule.get("mechanism") or "",
        rule.get("topic") or "",
    ]).lower()
    partners = {str(item).lower() for item in (rule.get("partner_ingredient_keywords") or [])}
    class_ingredients = {str(item).lower() for item in (rule.get("class_ingredient_keywords") or [])}

    if partners & class_ingredients:
        return False

    if any(token in clinical for token in _ANTIRETROVIRAL_TOKENS):
        if not (partners & _ANTIRETROVIRAL_TOKENS):
            return False

    if partners and not any(partner in clinical for partner in partners):
        return False

    return True


def is_boilerplate_text(text: str | None) -> bool:
    cleaned = (text or "").strip()
    if not cleaned:
        return True
    return any(pattern.search(cleaned) for pattern in BOILERPLATE_PATTERNS)


def sanitize_ingredient_keywords(keywords: list[str] | None) -> list[str]:
    cleaned: list[str] = []
    for keyword in keywords or []:
        token = str(keyword).strip().lower()
        if not token or token in NOISE_INGREDIENT_KEYWORDS:
            continue
        if token in KNOWN_PARTNER_INGREDIENTS:
            cleaned.append(token)
            continue
        if len(token) >= 5 and token.isalpha():
            cleaned.append(token)
    return list(dict.fromkeys(cleaned))


def _has_matchable_partner(rule: dict) -> bool:
    partners = sanitize_ingredient_keywords(rule.get("partner_ingredient_keywords"))
    rxclasses = [
        item for item in (rule.get("partner_rxclass_keywords") or [])
        if str(item).strip()
    ]
    return bool(partners or rxclasses)


def _rule_is_usable(rule: dict) -> bool:
    if not _clinical_partner_consistency(rule):
        return False
    if not _has_matchable_partner(rule):
        return False
    clinical = rule.get("clinical_effect") or ""
    mechanism = rule.get("mechanism") or ""
    if is_boilerplate_text(clinical) and is_boilerplate_text(mechanism):
        return False
    if len(clinical.strip()) < 35 and len(mechanism.strip()) < 35:
        return False
    return True


def _best_clinical_text(rule: dict) -> str:
    for field in ("clinical_effect", "mechanism", "management"):
        text = (rule.get(field) or "").strip()
        if text and not is_boilerplate_text(text):
            return text
    return (rule.get("clinical_effect") or rule.get("mechanism") or "").strip()


def _entry_quality_score(entry: dict) -> int:
    score = 0
    if entry.get("partner_ingredient_keywords"):
        score += 12
    if entry.get("partner_rxclass_keywords") and not entry.get("partner_ingredient_keywords"):
        score += 4
    if not is_boilerplate_text(entry.get("clinical_effect")):
        score += 10
    if entry.get("rule_origin") == "class_interaction":
        score += 3
    if entry.get("rule_origin") == "class_safety_topic":
        score += 1
    if is_boilerplate_text(entry.get("clinical_effect")):
        score -= 15
    if is_boilerplate_text(entry.get("management")):
        score -= 3
    return score


def _normalize_rule(rule: dict, class_payload: dict, *, rule_origin: str) -> dict:
    display_name = class_payload.get("display_name") or class_payload.get("class_id") or "Class"
    clinical = _best_clinical_text(rule)
    management = (rule.get("management") or "").strip()
    if is_boilerplate_text(management):
        management = "Monitor clinically and adjust therapy if the combination is continued."

    return {
        "pair_id": rule["rule_id"],
        "source_class_id": rule.get("class_id") or class_payload.get("class_id"),
        "source_class": display_name,
        "topic": rule.get("topic"),
        "ingredient_a_keywords": [],
        "rxclass_a_keywords": rule.get("class_rxclass_keywords") or class_payload.get("class_rxclass_keywords") or [],
        "ingredient_b_keywords": sanitize_ingredient_keywords(rule.get("partner_ingredient_keywords")),
        "rxclass_b_keywords": list(dict.fromkeys(rule.get("partner_rxclass_keywords") or [])),
        "severity_lexicomp": rule.get("severity_lexicomp"),
        "severity": rule.get("severity", "moderate"),
        "clinical_effect": clinical,
        "management": management,
        "mechanism": rule.get("mechanism") or rule.get("topic"),
        "validation": rule.get("validation"),
        "citation": (
            f"OpenRx summary from {display_name} class monograph topic "
            "(paraphrased draft — validate severity in Lexicomp)."
        ),
        "source": f"Class overview ({display_name})",
        "rule_origin": rule_origin,
    }


def _infer_safety_partners(text: str) -> tuple[list[str], list[str]]:
    lower = text.lower()
    ingredients: list[str] = []
    rxclasses: list[str] = []
    for hint, ing_set, rx_set in SAFETY_PARTNER_HINTS:
        if hint not in lower:
            continue
        ingredients.extend(ing_set)
        rxclasses.extend(rx_set)
    for drug in KNOWN_PARTNER_INGREDIENTS:
        if drug in lower:
            ingredients.append(drug)
    return list(dict.fromkeys(ingredients)), list(dict.fromkeys(rxclasses))


def _extract_safety_topic_rules(class_payload: dict) -> list[dict]:
    """Build pair hints from paraphrased safety topics that mention co-prescribed partners."""
    class_id = class_payload.get("class_id") or "unknown_class"
    display_name = class_payload.get("display_name") or class_id
    rules: list[dict] = []

    for topic in (class_payload.get("safety_issues") or {}).get("topics") or []:
        text = (topic.get("paraphrased_summary") or "").strip()
        if len(text) < 80 or is_boilerplate_text(text):
            continue
        lower = text.lower()
        if not any(
            token in lower
            for token in (
                "concomitant", "concurrent", "combined use", "coadminist",
                "with warfarin", "anticoagulant", "antiplatelet",
            )
        ):
            continue
        partner_ingredients, partner_rxclass = _infer_safety_partners(text)
        if not partner_ingredients and not partner_rxclass:
            continue

        topic_title = (topic.get("topic") or "Safety interaction").strip()
        rule_id = f"{class_id}__safety__{_slug(topic_title)}"
        rules.append(_normalize_rule(
            {
                "rule_id": rule_id,
                "class_id": class_id,
                "topic": topic_title,
                "severity": "moderate",
                "severity_lexicomp": "moderate",
                "clinical_effect": text[:320] + ("..." if len(text) > 320 else ""),
                "management": "Monitor for expected adverse effects if combination therapy continues.",
                "mechanism": topic_title,
                "class_rxclass_keywords": class_payload.get("class_rxclass_keywords") or [],
                "partner_ingredient_keywords": partner_ingredients,
                "partner_rxclass_keywords": partner_rxclass,
                "validation": {
                    "status": "paraphrased_pending_lexicomp",
                    "source_pdf": class_payload.get("source_pdf"),
                },
            },
            class_payload,
            rule_origin="class_safety_topic",
        ))

    return rules


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug[:72] or "topic"


@lru_cache(maxsize=1)
def load_class_overview_interaction_pairs() -> tuple[dict, ...]:
    if not CLASSES_DIR.is_dir():
        return tuple()

    pairs_by_id: dict[str, dict] = {}
    for path in sorted(CLASSES_DIR.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for rule in payload.get("interaction_rules") or []:
            if not _rule_is_usable(rule):
                continue
            normalized = _normalize_rule(rule, payload, rule_origin="class_interaction")
            pairs_by_id[normalized["pair_id"]] = normalized

        for rule in _extract_safety_topic_rules(payload):
            existing = pairs_by_id.get(rule["pair_id"])
            if existing is None or _entry_quality_score(rule) > _entry_quality_score(existing):
                pairs_by_id[rule["pair_id"]] = rule

    ranked = sorted(pairs_by_id.values(), key=lambda item: (-_entry_quality_score(item), item["pair_id"]))
    return tuple(ranked)


def interaction_pair_quality_score(entry: dict) -> int:
    return _entry_quality_score(entry)
