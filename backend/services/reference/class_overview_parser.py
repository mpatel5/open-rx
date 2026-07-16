"""
Parse ClinicalKey Drug Class Overview PDF text into structured draft rules.

PDFs stay local (Penn/ClinicalKey); only paraphrased structured drafts belong in-repo.
"""

from __future__ import annotations

import re
from pathlib import Path

from backend.services.reports.shippable_sources import sanitize_reference_url, scrub_citation_text

PARTNER_CLASS_HINTS: dict[str, list[str]] = {
    "nsaid": ["nonsteroidal anti-inflammatory", "nsaid", "cyclooxygenase inhibitor"],
    "nonsteroidal": ["nonsteroidal anti-inflammatory", "nsaid"],
    "potassium": ["potassium-sparing diuretic", "aldosterone antagonist", "potassium"],
    "potassium-sparing": ["potassium-sparing diuretic", "aldosterone antagonist"],
    "ace inhibitor": ["ace inhibitor", "angiotensin converting enzyme inhibitor"],
    "arb": ["angiotensin receptor blocker", "angiotensin ii receptor antagonist"],
    "raas": ["ace inhibitor", "angiotensin receptor blocker", "renin inhibitor"],
    "cns depressant": ["benzodiazepine", "opioid", "sedative", "hypnotic"],
    "opioid": ["opioid"],
    "benzodiazepine": ["benzodiazepine"],
    "anticoagulant": ["anticoagulant", "vitamin k antagonist"],
    "antiplatelet": ["antiplatelet", "platelet aggregation inhibitor"],
    "antipsychotic": ["antipsychotic"],
    "azole": ["azole antifungal", "cytochrome p450 3a4 inhibitor"],
    "cyp3a4": ["cytochrome p450 3a4 inhibitor", "cyp3a4 inhibitor"],
    "cyp1a2": ["cytochrome p450 1a2 inhibitor", "cyp1a2 inhibitor"],
    "cyp2c9": ["cytochrome p450 2c9 inhibitor", "cyp2c9 inhibitor"],
    "cyp2c19": ["cytochrome p450 2c19 inhibitor", "cyp2c19 inhibitor"],
    "macrolide": ["macrolide antibiotic"],
    "quinolone": ["quinolone"],
    "ssri": ["selective serotonin reuptake inhibitor"],
    "maoi": ["monoamine oxidase inhibitor"],
    "lithium": ["lithium"],
    "digoxin": ["digoxin"],
    "statin": ["hmg-coa reductase inhibitor", "statin"],
    "beta-blocker": ["beta-adrenergic blocker", "beta blocker"],
    "calcium channel blocker": ["calcium channel blocker"],
    "diuretic": ["diuretic"],
    "trimethoprim": ["trimethoprim", "sulfonamide"],
    "sulfonamide": ["sulfonamide"],
    "metformin": ["metformin", "biguanide"],
    "insulin": ["insulin"],
    "ppi": ["proton pump inhibitor"],
    "antihypertensive": ["antihypertensive"],
}

CLASS_RXCLASS_FROM_TITLE: dict[str, list[str]] = {
    "ace inhibitor": ["ace inhibitor", "angiotensin converting enzyme inhibitor"],
    "angiotensin-converting enzyme": ["ace inhibitor", "angiotensin converting enzyme inhibitor"],
    "arb": ["angiotensin receptor blocker", "angiotensin ii receptor antagonist"],
    "angiotensin receptor blocker": ["angiotensin receptor blocker", "angiotensin ii receptor antagonist"],
    "aldosterone": ["aldosterone antagonist", "potassium-sparing diuretic"],
    "beta-blocker": ["beta-adrenergic blocker", "beta blocker"],
    "calcium channel blocker": ["calcium channel blocker"],
    "statin": ["hmg-coa reductase inhibitor", "statin"],
    "hmg-coa": ["hmg-coa reductase inhibitor", "statin"],
    "nsaid": ["nonsteroidal anti-inflammatory", "nsaid"],
    "nonsteroidal antiinflammatory": ["nonsteroidal anti-inflammatory", "nsaid"],
    "ppi": ["proton pump inhibitor"],
    "benzodiazepine": ["benzodiazepine"],
    "nonbenzodiazepine sedative": ["sedative", "hypnotic"],
    "opioid": ["opioid"],
    "oral anticoagulant": ["anticoagulant", "vitamin k antagonist"],
    "lmwh": ["heparin", "low molecular weight heparin"],
    "sglt2": ["sodium-glucose cotransporter 2 inhibitor", "sglt2 inhibitor"],
    "glp-1": ["glucagon-like peptide-1", "glp-1 receptor agonist"],
    "dpp-4": ["dipeptidyl peptidase-4 inhibitor", "dpp-4 inhibitor"],
    "sulfonylurea": ["sulfonylurea"],
    "insulin": ["insulin"],
    "azole antifungal": ["azole antifungal"],
    "macrolide": ["macrolide antibiotic"],
    "quinolone": ["quinolone"],
    "penicillin": ["penicillin"],
    "cephalosporin": ["cephalosporin"],
    "carbapenem": ["carbapenem"],
    "ssri": ["selective serotonin reuptake inhibitor"],
    "snri": ["serotonin norepinephrine reuptake inhibitor"],
    "tca": ["tricyclic antidepressant"],
    "atypical antipsychotic": ["atypical antipsychotic", "antipsychotic"],
    "dopamine agonist": ["dopamine agonist"],
    "corticosteroid": ["corticosteroid"],
    "inhaled": ["inhaled corticosteroid"],
}

INTERACTION_END_MARKERS = ("Safety Issues", "Adverse Reactions", "References", "Therapeutic Use", "Pharmacology/Mechanism of Action")

NOISE_LINE_RE = re.compile(r"^\d{4,6}(\s+\d{4,6})*$")
PAGE_FOOTER_RE = re.compile(
    r"^(https://|OUTLINE|Clinical References|Published:|Copyright Elsevier|-- \d+ of \d+ --)",
    re.I,
)
INGREDIENT_FROM_REF_RE = re.compile(
    r"\(([a-z][a-z0-9\-]+(?: dihydrochloride| mesylate| hydrochloride| sodium| potassium)?)\)",
    re.I,
)
DRUG_LIST_RE = re.compile(
    r"\b(?:such as|including|e\.g\.|for example)\s+([^.]{5,200})\.",
    re.I,
)
REF_BLOCK_RE = re.compile(r"^(\d+)\.(.+)", re.DOTALL | re.MULTILINE)

THERAPEUTIC_SKIP_PREFIXES = (
    "indications", "therapeutic use", "hepatic", "renal", "dosing", "adjustment",
    "yes", "nr", "medguide", "rems",
)


def slug_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"\s*-\s*ClinicalKey\s*$", "", stem, flags=re.I)
    slug = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_")
    return slug or "unknown_class"


def display_name_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    return re.sub(r"\s*-\s*ClinicalKey\s*$", "", stem, flags=re.I).strip()


def infer_class_rxclass_keywords(title: str) -> list[str]:
    lower = title.lower()
    keywords: list[str] = []
    for hint, rxclasses in CLASS_RXCLASS_FROM_TITLE.items():
        if hint in lower:
            keywords.extend(rxclasses)
    if not keywords:
        keywords.append(lower.split("(")[0].strip())
    return list(dict.fromkeys(keywords))


def infer_severity(text: str) -> tuple[str, str | None]:
    lower = text.lower()
    if "contraindicated" in lower:
        return "high", "contraindicated"
    if any(p in lower for p in ("avoid coadministration", "avoid combination", "do not coadminister", "do not use with")):
        return "high", "major"
    if any(p in lower for p in ("avoid", "not recommended")):
        return "high", "major"
    if any(p in lower for p in ("monitor", "caution", "use caution", "reduce the dose", "reduce dose")):
        return "moderate", "moderate"
    return "moderate", "moderate"


def infer_partner_keywords(heading: str, body: str) -> tuple[list[str], list[str]]:
    combined = f"{heading} {body}".lower()
    rxclass: list[str] = []
    ingredients: list[str] = []

    for hint, classes in PARTNER_CLASS_HINTS.items():
        if hint in combined:
            rxclass.extend(classes)

    for match in DRUG_LIST_RE.finditer(body):
        fragment = match.group(1).lower()
        for token in re.split(r",|\band\b|;", fragment):
            token = token.strip()
            token = re.sub(r"^(such as|including|e\.g\.)\s*", "", token)
            if (3 <= len(token) <= 40 and token.isalpha()) or "-" in token:
                if token not in {"agents", "medications", "drugs", "products", "therapy"}:
                    ingredients.append(token)

    known_ingredients = {
        "warfarin", "aspirin", "ibuprofen", "naproxen", "lisinopril", "losartan",
        "spironolactone", "eplerenone", "amiloride", "triamterene", "metformin",
        "simvastatin", "atorvastatin", "amlodipine", "omeprazole", "fluconazole",
        "clarithromycin", "ciprofloxacin", "cimetidine", "amiodarone", "lithium",
        "digoxin", "trimethoprim", "sulfamethoxazole", "aliskiren", "everolimus",
        "sirolimus", "temsirolimus", "drospirenone", "cyclosporine", "metoclopramide",
        "droperidol", "linezolid", "methylene blue", "apixaban", "rivaroxaban",
        "clopidogrel", "potassium", "ramipril", "valsartan", "enalapril",
        "cabergoline", "bromocriptine", "pramipexole", "ropinirole", "rotigotine",
        "apomorphine",
    }
    for drug in known_ingredients:
        if drug in combined:
            ingredients.append(drug)

    return list(dict.fromkeys(ingredients)), list(dict.fromkeys(rxclass))


def _clean_line(line: str) -> str:
    line = line.strip()
    line = re.sub(r"\s+", " ", line)
    return line


def _is_heading(line: str) -> bool:
    if not line or len(line) > 90:
        return False
    if line.endswith("."):
        return False
    if NOISE_LINE_RE.match(line):
        return False
    if PAGE_FOOTER_RE.match(line):
        return False
    if line.lower().startswith(("view in article", "cross reference")):
        return False
    words = line.split()
    if len(words) > 12:
        return False
    if line.isupper() and len(words) <= 6:
        return True
    if words and words[0][0].isupper() and not line.startswith(("The ", "Use ", "Since ", "When ", "Although ", "Individuals ", "Patients ")):
        if any(ch.isdigit() for ch in line):
            return False
        return True
    return False


def _extract_section(text: str, start_marker: str, end_markers: tuple[str, ...]) -> str:
    start = text.find(start_marker)
    if start < 0:
        return ""
    start += len(start_marker)
    end = len(text)
    for marker in end_markers:
        idx = text.find(marker, start)
        if idx >= 0:
            end = min(end, idx)
    return text[start:end].strip()


def _parse_legends(section: str) -> list[str]:
    legends: list[str] = []
    patterns = (
        r"X\s*[–-]\s*Contraindicated",
        r"X-BBW\s*[–-]",
        r"BBW\s*[–-]",
        r"Yes\s*[–-]\s*Labeled",
        r"Yes\s*[†✝]\s*[–-]\s*Off-label",
        r"NR\s*[–-]\s*Off-label",
        r"Yes\s*[–-]\s*REMS",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, section, re.I):
            legends.append(_clean_line(match.group(0)))
    return list(dict.fromkeys(legends))


def _parse_narrative_blocks(section: str, *, skip_titles: set[str] | None = None) -> list[dict]:
    skip_titles = skip_titles or set()
    lines = [_clean_line(line) for line in section.splitlines()]
    lines = [line for line in lines if line and not PAGE_FOOTER_RE.match(line)]

    blocks: list[tuple[str, list[str]]] = []
    current_heading = ""
    current_body: list[str] = []

    for line in lines:
        if line.lower() in skip_titles:
            continue
        if _is_heading(line) and line.lower() not in skip_titles:
            if current_heading and current_body:
                blocks.append((current_heading, current_body))
            current_heading = line
            current_body = []
            continue
        if current_heading:
            if NOISE_LINE_RE.match(line):
                continue
            current_body.append(line)

    if current_heading and current_body:
        blocks.append((current_heading, current_body))

    topics: list[dict] = []
    for heading, body_lines in blocks:
        body = " ".join(body_lines)
        body = re.sub(r"\s+", " ", body).strip()
        if len(body) < 40:
            continue
        topics.append({
            "topic": heading,
            "summary": body[:600] + ("..." if len(body) > 600 else ""),
        })
    return topics


def _parse_interaction_blocks(section: str) -> list[dict]:
    blocks = _parse_narrative_blocks(section, skip_titles={"drug interactions", "drug interaction"})
    rules: list[dict] = []
    for item in blocks:
        body = item["summary"]
        heading = item["topic"]
        severity, severity_lexicomp = infer_severity(body)
        partner_ingredients, partner_rxclass = infer_partner_keywords(heading, body)
        rules.append({
            "topic": heading,
            "severity": severity,
            "severity_lexicomp": severity_lexicomp,
            "clinical_effect": body[:500] + ("..." if len(body) > 500 else ""),
            "management": _extract_management(body),
            "partner_ingredient_keywords": partner_ingredients,
            "partner_rxclass_keywords": partner_rxclass,
        })
    return rules


def _extract_management(body: str) -> str:
    lower = body.lower()
    for prefix in ("avoid ", "do not ", "monitor ", "use caution", "consider ", "reduce "):
        idx = lower.find(prefix)
        if idx >= 0:
            sentence = body[idx:]
            for stop in ".;":
                end = sentence.find(stop)
                if end > 20:
                    return sentence[: end + 1].strip()
            return sentence[:220].strip()
    sentences = re.split(r"(?<=[.!?])\s+", body)
    for sentence in reversed(sentences):
        if any(k in sentence.lower() for k in ("avoid", "monitor", "caution", "discontinue", "reduce", "contraindicated")):
            return sentence.strip()
    return sentences[-1].strip() if sentences else body[:220]


def _parse_dosing_adjustment_flags(section: str) -> list[dict]:
    flags: list[dict] = []
    blob = section.lower()
    if "hepatic" in blob and "impairment" in blob and "dosing" in blob:
        flags.append({
            "adjustment_type": "hepatic",
            "present_in_table": True,
            "note": "Class overview includes hepatic impairment dosing adjustment row for one or more agents.",
        })
    if "renal" in blob and "impairment" in blob and "dosing" in blob:
        flags.append({
            "adjustment_type": "renal",
            "present_in_table": True,
            "note": "Class overview includes renal impairment dosing adjustment row for one or more agents.",
        })
    return flags


def _parse_status_cell(line: str) -> str | None:
    stripped = line.strip()
    if "✝" in stripped or "†" in stripped:
        return "off_label_recommended"
    if re.fullmatch(r"NR", stripped, re.I):
        return "off_label_not_recommended"
    if re.fullmatch(r"Yes", stripped, re.I):
        return "labeled"
    return None


def _extract_therapeutic_table_lines(section: str) -> list[str]:
    lines: list[str] = []
    started = False
    for raw_line in section.splitlines():
        line = _clean_line(raw_line)
        if not line or NOISE_LINE_RE.match(line) or PAGE_FOOTER_RE.match(line):
            continue
        if line.lower() == "indications":
            started = True
            continue
        if "Yes – Labeled" in line or ("Off-label" in line and line.startswith("Yes")):
            break
        if not started:
            continue
        lines.append(line)
    return lines


def _is_dosing_row_indication(indication: str) -> bool:
    lower = indication.lower()
    return (
        ("hepatic" in lower or "renal" in lower)
        and ("impairment" in lower or "dosing" in lower or "adjustment" in lower)
    )


def _finalize_therapeutic_row(indication: str, cell_statuses: list[str]) -> dict | None:
    if len(indication) < 4 or not cell_statuses or _is_dosing_row_indication(indication):
        return None
    if "off_label_recommended" in cell_statuses:
        status_hint = "off_label_recommended"
    elif "off_label_not_recommended" in cell_statuses:
        status_hint = "off_label_not_recommended"
    elif "labeled" in cell_statuses:
        status_hint = "labeled"
    else:
        return None
    return {
        "indication_text": indication,
        "status_hint": status_hint,
        "source_line": indication,
        "column_statuses": cell_statuses,
    }


def _parse_off_label_entries(section: str) -> list[dict]:
    """Parse Therapeutic Use table rows (PDF text is column-major; status cells are separate lines)."""
    table_lines = _extract_therapeutic_table_lines(section)
    entries: list[dict] = []
    buffer: list[str] = []
    cell_statuses: list[str] = []
    past_drug_headers = False

    def flush_row() -> None:
        nonlocal buffer, cell_statuses
        indication = " ".join(buffer).strip()
        row = _finalize_therapeutic_row(indication, cell_statuses)
        if row:
            entries.append(row)
        buffer = []
        cell_statuses = []

    for line in table_lines:
        if not past_drug_headers:
            if line.lower() == "hepatic":
                past_drug_headers = True
                buffer = [line]
            continue

        status = _parse_status_cell(line)
        if status is not None:
            cell_statuses.append(status)
            continue

        if cell_statuses:
            flush_row()

        lower = line.lower()
        if lower in {"impairment", "dosing", "adjustment", "mesylate", "dihydrochloride", "hydrochloride"}:
            buffer.append(line)
            continue
        if re.fullmatch(r"\d{4,6}", line):
            continue

        buffer.append(line)

    if buffer and cell_statuses:
        flush_row()
    return entries


def _parse_therapeutic_narrative(section: str) -> str:
    paragraphs: list[str] = []
    for raw_line in section.splitlines():
        line = _clean_line(raw_line)
        if not line or NOISE_LINE_RE.match(line) or PAGE_FOOTER_RE.match(line):
            continue
        if _is_heading(line):
            continue
        if line.lower().startswith(("yes ", "nr ", "x ", "bbw", "indications", "hepatic", "renal")):
            continue
        if len(line) > 80 and line.endswith("."):
            paragraphs.append(line)
    return " ".join(paragraphs[:6])[:1200]


def _parse_references(text: str) -> list[dict]:
    refs_section = _extract_section(text, "References", ())
    if not refs_section:
        return []

    refs: list[dict] = []
    chunks = re.split(r"\n(?=\d+\.)", refs_section)
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        match = re.match(r"^(\d+)\.\s*(.+)", chunk, re.DOTALL)
        if not match:
            continue
        body = re.sub(r"\s+", " ", match.group(2)).strip()
        url_match = re.search(r"https://[^\s\)]+", body)
        raw_url = url_match.group(0) if url_match else None
        refs.append({
            "ref_id": match.group(1),
            "citation": (scrub_citation_text(body) or body)[:500],
            "reference_url": sanitize_reference_url(raw_url),
        })
    return refs[:120]


def _extract_ingredients_from_references(text: str) -> list[str]:
    refs = _extract_section(text, "References", ())
    found: list[str] = []
    for match in INGREDIENT_FROM_REF_RE.finditer(refs):
        raw = match.group(1).lower()
        raw = re.sub(r"\s+(dihydrochloride|mesylate|hydrochloride|sodium|potassium)$", "", raw)
        if len(raw) >= 4:
            found.append(raw)
    return list(dict.fromkeys(found))[:40]


def _extract_summary(text: str) -> str:
    idx = text.find("Summary")
    if idx < 0:
        return ""
    chunk = text[idx: idx + 2500]
    end = chunk.find("Pharmacology/Mechanism of Action")
    if end > 0:
        chunk = chunk[:end]
    chunk = re.sub(r"\s+", " ", chunk)
    return chunk.replace("Summary", "", 1).strip()[:800]


def _default_validation(filename: str) -> dict:
    return {
        "status": "draft_from_clinicalkey_pdf",
        "source_pdf": filename,
        "clinicalkey_checked": False,
        "lexicomp_checked": False,
    }


def parse_class_overview_text(text: str, *, filename: str) -> dict:
    title = display_name_from_filename(filename)
    class_id = slug_from_filename(filename)
    class_rxclass = infer_class_rxclass_keywords(title)
    class_ingredients = _extract_ingredients_from_references(text)

    summary = _extract_summary(text)
    pharmacology = _extract_section(
        text,
        "Pharmacology/Mechanism of Action",
        ("Therapeutic Use", "Comparative Efficacy", "Adverse Reactions"),
    )
    therapeutic_section = _extract_section(
        text,
        "Therapeutic Use",
        ("Comparative Efficacy", "Adverse Reactions", "Drug Interactions"),
    )
    comparative_efficacy = _extract_section(
        text,
        "Comparative Efficacy",
        ("Adverse Reactions", "Drug Interactions", "Safety Issues"),
    )
    adverse_section = _extract_section(
        text,
        "Adverse Reactions",
        ("Drug Interactions", "Safety Issues", "References"),
    )
    interaction_section = _extract_section(text, "Drug Interactions", INTERACTION_END_MARKERS)
    safety_section = _extract_section(text, "Safety Issues", ("References",))
    references = _parse_references(text)

    interactions = _parse_interaction_blocks(interaction_section)
    interaction_rules = []
    for index, item in enumerate(interactions, start=1):
        topic_slug = re.sub(r"[^a-z0-9]+", "_", item["topic"].lower())[:50].strip("_")
        interaction_rules.append({
            "rule_id": f"{class_id}__{topic_slug or index}",
            "class_id": class_id,
            "topic": item["topic"],
            "severity": item["severity"],
            "severity_lexicomp": item["severity_lexicomp"],
            "clinical_effect": item["clinical_effect"],
            "management": item["management"],
            "mechanism": item["topic"],
            "class_rxclass_keywords": class_rxclass,
            "class_ingredient_keywords": class_ingredients[:15],
            "partner_ingredient_keywords": item["partner_ingredient_keywords"],
            "partner_rxclass_keywords": item["partner_rxclass_keywords"],
            "validation": _default_validation(filename),
        })

    return {
        "class_id": class_id,
        "display_name": title,
        "source_pdf": filename,
        "ingest_version": 2,
        "class_rxclass_keywords": class_rxclass,
        "class_ingredient_keywords": class_ingredients,
        "summary": summary,
        "pharmacology": {
            "excerpt": re.sub(r"\s+", " ", pharmacology)[:1500] if pharmacology else "",
        },
        "therapeutic_use": {
            "legends": _parse_legends(therapeutic_section),
            "dosing_adjustment_flags": _parse_dosing_adjustment_flags(therapeutic_section),
            "off_label_entries": _parse_off_label_entries(therapeutic_section),
            "narrative": _parse_therapeutic_narrative(therapeutic_section),
            "table_excerpt": re.sub(r"\s+", " ", therapeutic_section)[:2500] if therapeutic_section else "",
        },
        "comparative_efficacy": {
            "excerpt": re.sub(r"\s+", " ", comparative_efficacy)[:2000] if comparative_efficacy else "",
        },
        "adverse_reactions": {
            "topics": _parse_narrative_blocks(
                adverse_section,
                skip_titles={"adverse reactions", "adverse reactions / side effects table"},
            ),
            "table_excerpt": re.sub(r"\s+", " ", adverse_section)[:2000] if adverse_section else "",
        },
        "safety_issues": {
            "legends": _parse_legends(safety_section),
            "topics": _parse_narrative_blocks(
                safety_section,
                skip_titles={"safety issues", "safety issues table"},
            ),
            "table_excerpt": re.sub(r"\s+", " ", safety_section)[:2000] if safety_section else "",
        },
        "references": references,
        "interaction_count": len(interaction_rules),
        "interaction_rules": interaction_rules,
        "counts": {
            "interaction_rules": len(interaction_rules),
            "off_label_entries": len(_parse_off_label_entries(therapeutic_section)),
            "dosing_adjustment_flags": len(_parse_dosing_adjustment_flags(therapeutic_section)),
            "adverse_reaction_topics": len(_parse_narrative_blocks(adverse_section, skip_titles={"adverse reactions"})),
            "safety_topics": len(_parse_narrative_blocks(safety_section, skip_titles={"safety issues"})),
            "references": len(references),
        },
    }


def parse_class_overview_pdf(path: str | Path) -> dict:
    import fitz

    path = Path(path)
    doc = fitz.open(path)
    text = "\n".join(page.get_text() for page in doc)
    doc.close()
    return parse_class_overview_text(text, filename=path.name)
