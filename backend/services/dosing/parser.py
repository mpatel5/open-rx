"""
OpenRx Module: Dose Label Parser

HARDCODED
----------
• ACTION_KEYWORDS, section regex patterns, renal/hepatic phrase matchers
• Override hint thresholds used alongside dose_rule_db content

DYNAMIC
-------
• Rules persisted in dose_rule_db after DailyMed SPL extraction
"""

from __future__ import annotations

import re

# --- Override section helpers (interactions, geriatric) ---

OVERRIDE_MAX_DOSE_PATTERN = re.compile(
    r"(?:maximum|max(?:imum)?(?: recommended)? dose|recommended dose|limit(?:ed)? to|up to)\s*(?:is\s*)?"
    r"(\d+(?:\.\d+)?)\s*mg",
    re.IGNORECASE,
)

INTERACTION_MAX_DOSE_PATTERN = re.compile(
    r"(?:do not exceed|not exceed|maximum|max(?:imum)?(?: recommended)? dose|recommended dose|"
    r"limit(?:ed)? to|up to)[^\.]{0,50}?(\d+(?:\.\d+)?)\s*mg",
    re.IGNORECASE,
)


def find_interaction_clause(label_text: str, interactant: str) -> str | None:
    if not label_text or not interactant:
        return None
    lower = label_text.lower()
    target = interactant.lower()
    if target not in lower:
        return None
    idx = lower.find(target)
    start = max(0, idx - 120)
    end = min(len(label_text), idx + len(interactant) + 180)
    return label_text[start:end].strip()


def parse_geriatric_max_daily_mg(label_text: str) -> float | None:
    if not label_text:
        return None
    match = OVERRIDE_MAX_DOSE_PATTERN.search(label_text)
    if match:
        return float(match.group(1))
    match = re.search(r"(\d+(?:\.\d+)?)\s*mg", label_text, re.I)
    return float(match.group(1)) if match else None


def parse_interaction_max_daily_mg(label_text: str, interactant: str | None = None) -> float | None:
    """Extract interaction dose cap from FDA drug-interactions section text."""
    if not label_text:
        return None
    clause = find_interaction_clause(label_text, interactant) if interactant else None
    for text in (clause, label_text):
        if not text:
            continue
        for pattern in (INTERACTION_MAX_DOSE_PATTERN, OVERRIDE_MAX_DOSE_PATTERN):
            match = pattern.search(text)
            if match:
                return float(match.group(1))
    return None


def parse_apixaban_dose_reduction_criteria(label_text: str) -> dict | None:
    """Parse apixaban dose-reduction criteria and target dose from FDA dosage section."""
    if not label_text:
        return None

    lower = label_text.lower()
    age_match = re.search(r"age\s*(?:≥|>=|of at least)\s*(\d+)", label_text, re.I)
    weight_match = re.search(r"(?:body\s+)?weight\s*(?:≤|<=)\s*(\d+(?:\.\d+)?)\s*kg", label_text, re.I)
    creatinine_match = re.search(
        r"(?:serum\s+)?creatinine\s*(?:≥|>=)\s*(\d+(?:\.\d+)?)\s*mg\s*/\s*dl",
        label_text,
        re.I,
    )
    min_criteria = None
    if re.search(r"(?:any|at least|≥)\s*(?:two|2)\s+of\s+the\s+following", lower):
        min_criteria = 2

    parsed_fields = [age_match, weight_match, creatinine_match]
    if sum(field is not None for field in parsed_fields) < 2 or min_criteria is None:
        return None

    max_recommended_dose = None
    dose_match = re.search(
        r"(?:reduce(?:d)?\s+dose\s+to|use)\s*(\d+(?:\.\d+)?)\s*mg\s*(?:twice|two times)\s*(?:daily|a day|per day)",
        label_text,
        re.I,
    )
    if dose_match:
        max_recommended_dose = f"{dose_match.group(1)} mg PO BID"

    return {
        "age_threshold": int(age_match.group(1)) if age_match else None,
        "weight_kg_threshold": float(weight_match.group(1)) if weight_match else None,
        "creatinine_mg_dl_threshold": float(creatinine_match.group(1)) if creatinine_match else None,
        "min_criteria": min_criteria,
        "max_recommended_dose": max_recommended_dose,
    }


# --- Dose rule extraction from SPL dosing excerpts ---

RENAL_CONTEXT = re.compile(
    r"(?:egfr|gfr|crcl|creatinine clearance|renal impairment|renal function|kidney)",
    re.IGNORECASE,
)
HEPATIC_CONTEXT = re.compile(
    r"(?:hepatic|liver|cirrhosis|child-pugh|bilirubin)",
    re.IGNORECASE,
)
DIALYSIS_CONTEXT = re.compile(
    r"(?:dialysis|hemodialysis|hd\b|peritoneal dialysis|\bpd\b)",
    re.IGNORECASE,
)
TDM_CONTEXT = re.compile(
    r"(?:therapeutic (?:range|concentration|level|serum)|trough concentration|target (?:trough|level|concentration))",
    re.IGNORECASE,
)

TDM_LAB_ALIASES = {
    "divalproex": "valproate_level",
    "valproic_acid": "valproate_level",
    "aminophylline": "theophylline_level",
}


def _tdm_lab_key(ingredient: str, unit: str) -> str:
    ing = ingredient.lower().replace(" ", "_")
    if ing == "vancomycin":
        return "vancomycin_trough"
    if ing in TDM_LAB_ALIASES:
        return TDM_LAB_ALIASES[ing]
    return f"{ing}_level"

ACTION_KEYWORDS = [
    (re.compile(r"\b(contraindicated|do not use|do not initiate|avoid use)\b", re.I), "contraindicated"),
    (re.compile(r"\b(avoid|not recommended)\b", re.I), "avoid"),
    (re.compile(r"\b(extend(?:ed)? interval|dosing interval|every \d+|\d+ to \d+ hours)\b", re.I), "extend_interval"),
    (re.compile(r"\b(reduce|decrease|lower|cut)\b", re.I), "reduce_dose"),
    (re.compile(r"\b(no adjustment|no dose adjustment|without adjustment)\b", re.I), "no_adjustment"),
]

MAX_DOSE_PATTERN = re.compile(
    r"(?:maximum|max(?:imum)?(?: recommended)? dose|limit(?:ed)? to|up to)\s*(?:is\s*)?"
    r"(\d+(?:\.\d+)?)\s*mg(?:\s*/\s*day|\s+daily|\s+per day)?",
    re.IGNORECASE,
)
THERAPEUTIC_RANGE_PATTERN = re.compile(
    r"(?:therapeutic (?:range|concentration|level|serum)|target (?:trough|level|concentration)|"
    r"trough concentration|maintain(?:ance)? (?:level|concentration))[^\.]{0,60}?"
    r"(\d+(?:\.\d+)?)\s*(?:to|-)\s*(\d+(?:\.\d+)?)\s*(ng/mL|mcg/mL|mg/L|mEq/L|mmol/L)?",
    re.IGNORECASE,
)
TOXIC_THRESHOLD_PATTERN = re.compile(
    r"(?:above|exceed(?:s|ing)?|greater than|>|toxic(?:ity)?(?: at| if| when)?)[^\.]{0,40}?"
    r"(\d+(?:\.\d+)?)\s*(ng/mL|mcg/mL|mg/L|mEq/L|mmol/L)?",
    re.IGNORECASE,
)
MG_KG_DAY_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:to|-)\s*(\d+(?:\.\d+)?)\s*mg\s*/\s*kg\s*/\s*(?:day|d)",
    re.IGNORECASE,
)
MG_KG_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:to|-)\s*(\d+(?:\.\d+)?)\s*mg\s*/\s*kg(?!/day)",
    re.IGNORECASE,
)
MG_KG_SINGLE = re.compile(r"(\d+(?:\.\d+)?)\s*mg\s*/\s*kg", re.IGNORECASE)
MAX_MG_KG_DAY = re.compile(
    r"(?:do not exceed|not exceed|maximum|max(?:imum)?)\s*(?:\d+\s*doses[^\.]{0,30})?"
    r"(\d+(?:\.\d+)?)\s*mg\s*/\s*kg(?:\s*/\s*(?:day|d)|\s+per\s+day)",
    re.IGNORECASE,
)


def _infer_action(clause: str) -> str:
    if re.search(r"maximum recommended dose|max(?:imum)?(?: recommended)? dose", clause, re.I):
        if re.search(r"\b(do not use|contraindicated|avoid use)\b", clause, re.I):
            return "contraindicated"
        return "reduce_dose"
    for pattern, action in ACTION_KEYWORDS:
        if pattern.search(clause):
            return action
    return "reduce_dose"


def _infer_metric(text: str) -> str:
    lower = text.lower()
    egfr_hits = len(re.findall(r"\begfr\b|\bgfr\b", lower))
    crcl_hits = len(re.findall(r"\bcrcl\b|creatinine clearance", lower))
    return "egfr" if egfr_hits >= crcl_hits else "crcl"


def _clause_after(text: str, start: int, length: int = 220) -> str:
    return text[start:start + length].strip(" .;,")


def _extract_label_reference_clause(text: str, family: str) -> str | None:
    """Prefer actionable dosing-section clauses over contraindication fragments."""
    from backend.services.reports.clinical_text import is_usable_renal_dose_guidance

    keyword_match = RENAL_CONTEXT if family == "renal" else HEPATIC_CONTEXT
    if family == "renal":
        dosage_match = re.search(
            r"\[Dosage and Administration\](.*?)(?:\[(?:Contraindications|Warnings|OVERDOSAGE)|\Z)",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        if dosage_match:
            dosage_text = dosage_match.group(1)
            match = keyword_match.search(dosage_text)
            if match:
                clause = _clause_after(dosage_text, match.start(), 300)
                if is_usable_renal_dose_guidance(clause):
                    return clause

    match = keyword_match.search(text)
    if not match:
        return None
    clause = _clause_after(text, match.start(), 300)
    if is_usable_renal_dose_guidance(clause):
        return clause
    return None


def _extract_max_dose(clause: str) -> str | None:
    match = MAX_DOSE_PATTERN.search(clause)
    if match:
        return f"{match.group(1)} mg PO daily (from label)"
    dose_match = re.search(r"(\d+(?:\.\d+)?)\s*mg", clause, re.I)
    if dose_match:
        return f"{dose_match.group(1)} mg (from label)"
    return None


def _add_band(bands: list[dict], band: dict) -> None:
    key = (band.get("min"), band.get("max"), band.get("action"))
    if any((b.get("min"), b.get("max"), b.get("action")) == key for b in bands):
        return
    bands.append(band)


def parse_renal_bands(text: str) -> list[dict]:
    if not RENAL_CONTEXT.search(text):
        return []

    bands: list[dict] = []
    patterns: list[tuple[re.Pattern, str]] = [
        (
            re.compile(
                r"(?:egfr|gfr|crcl|creatinine clearance)[^\d]{0,40}between\s+"
                r"(\d+(?:\.\d+)?)\s+and\s+(\d+(?:\.\d+)?)",
                re.IGNORECASE,
            ),
            "range",
        ),
        (
            re.compile(
                r"(?:egfr|gfr|crcl|creatinine clearance)[^\d]{0,40}"
                r"(\d+(?:\.\d+)?)\s*(?:to|-)\s*(\d+(?:\.\d+)?)\s*(?:ml/min|mL/min)?",
                re.IGNORECASE,
            ),
            "range",
        ),
        (
            re.compile(
                r"(?:egfr|gfr|crcl)[^\d]{0,40}(?:≥|>=|greater than or equal to|at least)\s*(\d+(?:\.\d+)?)",
                re.IGNORECASE,
            ),
            "min",
        ),
        (
            re.compile(
                r"(?:do not use|contraindicated|avoid)[^\.]{0,80}?(?:egfr|gfr|crcl)[^\d]{0,40}"
                r"(?:below|under|less than|<|≤)\s*(\d+(?:\.\d+)?)",
                re.IGNORECASE,
            ),
            "max_strict",
        ),
        (
            re.compile(
                r"(?:egfr|gfr|crcl)[^\d]{0,40}(?:below|under|less than|<|≤)\s*(\d+(?:\.\d+)?)",
                re.IGNORECASE,
            ),
            "max",
        ),
    ]

    seen_max: set[float] = set()
    for pattern, kind in patterns:
        for match in pattern.finditer(text):
            clause = _clause_after(text, match.start())
            action = _infer_action(clause)
            max_dose = _extract_max_dose(clause) or clause[:160]

            if kind == "range":
                low, high = float(match.group(1)), float(match.group(2))
                if low > high:
                    low, high = high, low
                _add_band(bands, {
                    "min": low,
                    "max": high,
                    "action": action,
                    "max_daily_dose": max_dose,
                    "how_to_adjust": clause,
                })
            elif kind == "min":
                _add_band(bands, {
                    "min": float(match.group(1)),
                    "action": action,
                    "max_daily_dose": max_dose,
                    "how_to_adjust": clause,
                })
            else:
                threshold = float(match.group(1))
                if threshold in seen_max:
                    continue
                seen_max.add(threshold)
                band_action = "contraindicated" if kind == "max_strict" else action
                _add_band(bands, {
                    "max": threshold - 0.1,
                    "action": band_action,
                    "max_daily_dose": max_dose if kind != "max_strict" else "Do not use",
                    "how_to_adjust": clause,
                })

    bands.sort(key=lambda b: (b.get("min") is not None, b.get("min") or 0), reverse=True)
    return bands


def parse_hepatic_bands(text: str) -> list[dict]:
    if not HEPATIC_CONTEXT.search(text):
        return []

    bands = []
    for match in re.finditer(
        r"(?:child-pugh|hepatic impairment|liver impairment)[^\.]{0,120}",
        text,
        re.IGNORECASE,
    ):
        clause = match.group(0)
        action = _infer_action(clause)
        bands.append({
            "action": action,
            "max_daily_dose": _extract_max_dose(clause) or "See label",
            "how_to_adjust": clause,
            "severity_level": "moderate",
        })
        break
    return bands


def parse_dialysis_rule(text: str) -> dict | None:
    if not DIALYSIS_CONTEXT.search(text):
        return None
    for match in re.finditer(
        r"(?:dialysis|hemodialysis|hd\b|peritoneal dialysis)[^\.]{0,160}",
        text,
        re.IGNORECASE,
    ):
        clause = match.group(0)
        return {
            "action": _infer_action(clause),
            "max_daily_dose": _extract_max_dose(clause) or "See label",
            "how_to_adjust": clause,
        }
    return None


def parse_tdm_rule(text: str, ingredient: str) -> dict | None:
    ing = ingredient.lower()
    if not TDM_CONTEXT.search(text):
        return None

    range_match = THERAPEUTIC_RANGE_PATTERN.search(text)
    if not range_match:
        return None

    low, high = float(range_match.group(1)), float(range_match.group(2))
    unit = (range_match.group(3) or "mcg/mL").replace(" ", "")
    lab_key = _tdm_lab_key(ing, unit)

    toxic_match = TOXIC_THRESHOLD_PATTERN.search(text[range_match.end(): range_match.end() + 120])
    if toxic_match:
        toxic_threshold = float(toxic_match.group(1))
    else:
        from backend.clinical_config import parser_fallback_config

        fallback = parser_fallback_config() or {}
        multiplier = float(fallback.get("toxic_threshold_multiplier") or 1.5)
        toxic_threshold = high * multiplier

    clause = _clause_after(text, range_match.start(), 200)
    return {
        "lab_key": lab_key,
        "lab_unit": unit,
        "ingredients": [ing],
        "therapeutic_range": [low, high],
        "toxic_threshold": toxic_threshold,
        "below_range_action": "increase_dose",
        "above_range_action": "reduce_dose",
        "toxic_action": "hold_and_treat",
        "how_to_adjust_high": clause,
        "how_to_adjust_low": f"Subtherapeutic {lab_key.replace('_', ' ')} — verify adherence and recheck level per label.",
        "how_to_adjust_toxic": f"Toxic {lab_key.replace('_', ' ')} — hold dose and manage per label/protocol.",
        "indication_note": clause[:200],
    }


def parse_pediatric_rule(text: str) -> dict | None:
    day_match = MG_KG_DAY_PATTERN.search(text)
    range_match = MG_KG_PATTERN.search(text)
    single_match = MG_KG_SINGLE.search(text)
    max_day_match = MAX_MG_KG_DAY.search(text)

    if day_match:
        low, high = float(day_match.group(1)), float(day_match.group(2))
        clause = _clause_after(text, day_match.start(), 180)
        rule = {
            "dosing_model": "daily",
            "min_mg_per_kg_day": low,
            "max_mg_per_kg_day": high,
            "max_recommended_dose": f"{low}–{high} mg/kg/day (from label)",
            "how_to_adjust": clause,
        }
        if max_day_match:
            rule["absolute_max_daily_mg"] = float(max_day_match.group(1))
            rule["absolute_max_daily_mg_per_kg"] = True
        return rule

    if not range_match and not single_match:
        return None

    if range_match:
        low, high = float(range_match.group(1)), float(range_match.group(2))
        max_rec = f"{low}–{high} mg/kg/dose (from label)"
    else:
        val = float(single_match.group(1))
        low, high = val * 0.5, val
        max_rec = f"{val} mg/kg/dose (from label)"

    clause = _clause_after(text, (range_match or single_match).start(), 180)
    per_dose = "per dose" in clause.lower() or "every" in clause.lower()
    rule = {
        "dosing_model": "per_dose" if per_dose else "daily",
        "min_mg_per_kg_dose": low,
        "max_mg_per_kg_dose": high,
        "max_recommended_dose": max_rec,
        "how_to_adjust": clause,
    }
    if max_day_match:
        rule["absolute_max_daily_mg"] = float(max_day_match.group(1))
        rule["absolute_max_daily_mg_per_kg"] = True
    return rule


def _label_guideline(reference_url: str | None) -> str:
    return "FDA DailyMed SPL label"


def parse_dosing_excerpt(
    excerpt: str,
    ingredient: str,
    reference_url: str | None = None,
) -> list[dict]:
    """Return dose rules extracted from a DailyMed dosing excerpt."""
    if not excerpt or len(excerpt.strip()) < 40:
        return []

    text = excerpt.replace("\n", " ")
    rules = []
    ing = ingredient.lower()
    guideline = _label_guideline(reference_url)

    renal_bands = parse_renal_bands(text)
    if renal_bands:
        rules.append({
            "rule_id": f"spl_renal_{ing}",
            "family": "renal",
            "rule_type": "renal_band",
            "source": "dailymed_spl",
            "payload": {
                "ingredients": [ing],
                "metric": _infer_metric(text),
                "bands": renal_bands,
                "guideline": guideline,
                "reference_url": reference_url,
            },
        })

    dialysis = parse_dialysis_rule(text)
    if dialysis:
        rules.append({
            "rule_id": f"spl_dialysis_{ing}",
            "family": "dialysis",
            "rule_type": "dialysis",
            "source": "dailymed_spl",
            "payload": {
                "ingredients": [ing],
                **dialysis,
                "guideline": guideline,
                "reference_url": reference_url,
            },
        })

    tdm = parse_tdm_rule(text, ing)
    if tdm:
        rules.append({
            "rule_id": f"spl_tdm_{ing}",
            "family": "tdm",
            "rule_type": "tdm",
            "source": "dailymed_spl",
            "payload": {
                **tdm,
                "guideline": guideline,
                "reference_url": reference_url,
            },
        })

    hepatic_bands = parse_hepatic_bands(text)
    for idx, band in enumerate(hepatic_bands):
        rules.append({
            "rule_id": f"spl_hepatic_{ing}_{idx}",
            "family": "hepatic",
            "rule_type": "hepatic",
            "source": "dailymed_spl",
            "payload": {
                "ingredients": [ing],
                "severity_level": band.get("severity_level", "moderate"),
                "action": band["action"],
                "max_daily_dose": band["max_daily_dose"],
                "how_to_adjust": band["how_to_adjust"],
                "guideline": guideline,
                "reference_url": reference_url,
            },
        })

    pediatric = parse_pediatric_rule(text)
    if pediatric:
        model = pediatric.pop("dosing_model")
        rules.append({
            "rule_id": f"spl_pediatric_{ing}",
            "family": "pediatric",
            "rule_type": f"pediatric_{model}",
            "source": "dailymed_spl",
            "payload": {
                "ingredients": [ing],
                **pediatric,
                "guideline": guideline,
                "reference_url": reference_url,
            },
        })

    # Label reference when dosing section mentions adjustment context but bands didn't parse
    families_found = {r["family"] for r in rules}
    if RENAL_CONTEXT.search(text) and "renal" not in families_found:
        rules.append(_label_reference_rule(ing, "renal", text, reference_url))
    if HEPATIC_CONTEXT.search(text) and "hepatic" not in families_found:
        rules.append(_label_reference_rule(ing, "hepatic", text, reference_url))

    return rules


def _label_reference_rule(
    ingredient: str,
    family: str,
    text: str,
    reference_url: str | None,
) -> dict:
    clause = _extract_label_reference_clause(text, family)
    return {
        "rule_id": f"spl_ref_{family}_{ingredient}",
        "family": family,
        "rule_type": "label_reference",
        "source": "dailymed_spl",
        "payload": {
            "ingredients": [ingredient],
            "topic": family,
            "how_to_adjust": clause or "Review FDA label dosing section.",
            "label_excerpt": text[:1200],
            "guideline": _label_guideline(reference_url),
            "reference_url": reference_url,
        },
    }


def extract_rules_from_documents(documents: dict[str, dict]) -> list[dict]:
    extracted = []
    for doc in documents.values():
        excerpt = doc.get("dosing_excerpt")
        if not excerpt:
            continue
        extracted.extend(parse_dosing_excerpt(
            excerpt,
            doc["ingredient"],
            doc.get("reference_url"),
        ))
    return extracted
