"""Parse ADA Standards of Care extracted.txt into recommendation-level records.

Tier 6 packages under ``data/evidence/diabetes/ada/soc_2026_*`` are the
source of truth. This module does not scrape or re-download PDFs.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from backend.paths import PROJECT_ROOT

ADA_PARTITION = PROJECT_ROOT / "data" / "evidence" / "diabetes" / "ada"
RECOMMENDATIONS_DIR = ADA_PARTITION / "recommendations"
RECOMMENDATIONS_JSONL = RECOMMENDATIONS_DIR / "ada_2026_recommendations.jsonl"
DOWNLOADED_AT = "2026-07-18"
EFFECTIVE_YEAR = 2026
SUPERSEDES_VERSION = "2025"

_SOFT_HYPHEN = "\u00ad"
_PAGE_MARKER = re.compile(r"^S(\d+)\s*$", re.MULTILINE)
# Body must start with a capital letter so values like "1.73 m2" are not IDs.
_REC_START = re.compile(
    r"^(?P<num>(?P<section>\d{1,2})\.(?P<item>\d+)(?P<letter>[a-z])?)\s+"
    r"(?P<body>[A-Z].+)$"
)
_GRADE_TOKEN = re.compile(r"(?:^|[.!?]\s+|\s)(?P<grade>[ABCE])(?:\s|$)")
_TABLE_REF = re.compile(r"\bTable\s+(\d+\.\d+)", re.IGNORECASE)
_FIG_REF = re.compile(r"\b(?:Fig\.|Figure)\s+(\d+\.\d+)", re.IGNORECASE)
_ALL_CAPS_HEADING = re.compile(r"^[A-Z][A-Z0-9 ,/&\-—–\(\):]{10,}$")
_TITLE_HEADING = re.compile(
    r"^(?![0-9]+\.)[A-Z][A-Za-z0-9 ,/\-—–\(\)&:]{8,80}$"
)
_NOISE_LINE = re.compile(
    r"^(Diabetes Care Volume|Downloaded from|diabetesjournals\.org|"
    r"Chronic Kidney Disease and Risk Management|"
    r"Pharmacologic Approaches to Glycemic Treatment|"
    r"Cardiovascular Disease and Risk Management|"
    r"Management of Diabetes in Pregnancy|"
    r"American Diabetes Association|"
    r"Professional Practice Committee|"
    r"Suggested citation:|"
    r"©\s*20\d\d|"
    r"Readers may use this work|"
    r"Duality of interest|"
    r"This section has received endorsement)",
    re.IGNORECASE,
)
_REF_HEADING = re.compile(r"^References$", re.IGNORECASE)
_RECOMMENDATION_LABEL = re.compile(r"^Recommendations?$", re.IGNORECASE)

SECTION_TITLES: dict[str, str] = {
    "1": "Improving Care and Promoting Health in Populations",
    "2": "Diagnosis and Classification of Diabetes",
    "3": "Prevention or Delay of Diabetes and Associated Comorbidities",
    "4": "Comprehensive Medical Evaluation and Assessment of Comorbidities",
    "5": "Facilitating Positive Health Behaviors and Well-being to Improve Health Outcomes",
    "6": "Glycemic Goals, Hypoglycemia, and Hyperglycemic Crises",
    "7": "Diabetes Technology",
    "8": "Obesity and Weight Management for the Prevention and Treatment of Type 2 Diabetes",
    "9": "Pharmacologic Approaches to Glycemic Treatment",
    "10": "Cardiovascular Disease and Risk Management",
    "11": "Chronic Kidney Disease and Risk Management",
    "12": "Retinopathy, Neuropathy, and Foot Care",
    "13": "Older Adults",
    "14": "Children and Adolescents",
    "15": "Management of Diabetes in Pregnancy",
    "16": "Diabetes Care in the Hospital",
    "17": "Diabetes Advocacy",
}

PACKAGE_ROLE_RULES: dict[str, dict[str, Any]] = {
    "dc26sint": {
        "document_role": "administrative",
        "retrieval_enabled": False,
        "retrieval_priority": 0,
        "supports_patient_recommendations": False,
        "classification_notes": "Introduction and methodology; not patient-specific guidance.",
    },
    "dc26sdis": {
        "document_role": "administrative",
        "retrieval_enabled": False,
        "retrieval_priority": 0,
        "supports_patient_recommendations": False,
        "classification_notes": "Disclosures / duality of interest.",
    },
    "dc26srev": {
        "document_role": "revision_summary",
        "retrieval_enabled": True,
        "retrieval_priority": 10,
        "supports_patient_recommendations": False,
        "classification_notes": "Searchable for update tracking only; must not drive patient-specific recommendations.",
    },
    "dca_soc_2026_suppl": {
        "document_role": "administrative",
        "retrieval_enabled": False,
        "retrieval_priority": 0,
        "supports_patient_recommendations": False,
        "classification_notes": "Supplement is an index/cross-reference, not clinical recommendations.",
    },
}


@dataclass
class AdaRecommendation:
    id: str
    organization: str
    version: str
    section_number: str
    section_title: str
    recommendation_number: str
    recommendation_text: str
    evidence_grade: str | None
    evidence_grades: list[str] = field(default_factory=list)
    subsection_path: list[str] = field(default_factory=list)
    page: int | None = None
    journal_page: str | None = None
    source_package: str = ""
    document_role: str = "clinical_guideline"
    rationale: str = ""
    table_refs: list[str] = field(default_factory=list)
    figure_refs: list[str] = field(default_factory=list)
    extraction_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def list_ada_packages(root: Path | None = None) -> list[Path]:
    base = root or ADA_PARTITION
    return sorted(
        p for p in base.iterdir() if p.is_dir() and p.name.startswith("soc_2026_")
    )


def package_stem(package_dir: Path) -> str:
    """Map ``soc_2026_dc26s011_2026`` → ``dc26s011``."""
    name = package_dir.name
    m = re.search(r"(dc26s\d+|dc26s(?:int|dis|rev)|dca_soc_2026_suppl)", name)
    return m.group(1) if m else name


def clinical_section_number(stem: str) -> str | None:
    m = re.fullmatch(r"dc26s(\d+)", stem)
    if not m:
        return None
    return str(int(m.group(1)))


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def classify_package(package_dir: Path, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    stem = package_stem(package_dir)
    section = clinical_section_number(stem)
    if section is not None:
        return {
            "document_role": "clinical_guideline",
            "retrieval_enabled": True,
            "retrieval_priority": 100,
            "supports_patient_recommendations": True,
            "section_number": section,
            "section_title": SECTION_TITLES.get(section),
            "classification_notes": f"ADA Standards of Care section {section} clinical recommendations.",
        }
    if stem in PACKAGE_ROLE_RULES:
        out = dict(PACKAGE_ROLE_RULES[stem])
        if stem == "dca_soc_2026_suppl" and meta:
            # Confirm index-like content when extracted text is available.
            extracted = package_dir / "extracted.txt"
            if extracted.is_file():
                head = extracted.read_text(encoding="utf-8", errors="replace")[:400].lower()
                if "index" in head:
                    out["classification_notes"] = (
                        "Supplement PDF is an alphabetical index; excluded from clinical retrieval."
                    )
        return out
    return {
        "document_role": "administrative",
        "retrieval_enabled": False,
        "retrieval_priority": 0,
        "supports_patient_recommendations": False,
        "classification_notes": f"Unrecognized ADA package stem {stem!r}; defaulted to administrative.",
    }


def lifecycle_fields(package_dir: Path) -> dict[str, Any]:
    source = package_dir / "source.pdf"
    digest = sha256_file(source)
    return {
        "sha256": digest,
        "downloaded_at": DOWNLOADED_AT,
        "effective_year": EFFECTIVE_YEAR,
        "status": "active",
        "supersedes_version": SUPERSEDES_VERSION,
        "official_source": True,
        "permission_status": "internal_research_only",
    }


def update_package_meta(package_dir: Path) -> dict[str, Any]:
    meta_path = package_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    classification = classify_package(package_dir, meta)
    lifecycle = lifecycle_fields(package_dir)
    meta.update(classification)
    meta.update(lifecycle)
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def update_all_package_metas(root: Path | None = None) -> list[dict[str, Any]]:
    return [update_package_meta(p) for p in list_ada_packages(root)]


def _clean_line(line: str) -> str:
    return line.replace(_SOFT_HYPHEN, "").strip()


def _join_rec_lines(raw_lines: list[str]) -> str:
    """Join extraction lines, repairing soft-hyphen and hard-hyphen wraps."""
    out = ""
    pending_wrap = False
    for raw in raw_lines:
        ended_soft = _SOFT_HYPHEN in raw
        # Hard hyphen at EOL is usually a compound word continued on next line.
        ended_hard = bool(re.search(r"[A-Za-z]-\s*$", raw)) and not ended_soft
        # Slash wrap: "mL/min/" + "1.73 m2"
        ended_slash = bool(re.search(r"/\s*$", raw)) and not ended_soft and not ended_hard
        piece = raw.replace(_SOFT_HYPHEN, "").strip()
        if not piece:
            continue
        if not out:
            out = piece
        elif pending_wrap:
            out += piece
        else:
            out += " " + piece
        pending_wrap = ended_soft or ended_hard or ended_slash
    return re.sub(r"\s+", " ", out).strip()


def _join_hyphen_breaks(text: str) -> str:
    # Rejoin words split across lines with soft hyphens or hard hyphen+newline.
    text = text.replace(_SOFT_HYPHEN + "\n", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text


def _is_noise(line: str) -> bool:
    s = line.strip()
    if not s:
        return True
    if _PAGE_MARKER.match(s):
        return True
    if _NOISE_LINE.match(s):
        return True
    if s.startswith("http://") or s.startswith("https://"):
        return True
    if re.fullmatch(r"S\d+", s):
        return True
    return False


def _extract_grades(text: str) -> list[str]:
    grades: list[str] = []
    for m in re.finditer(r"(?:^|[.!?]\s+)([ABCE])(?=\s|$|[A-Z])", text):
        grades.append(m.group(1))
    # Also capture trailing single-letter grades after the last sentence fragment.
    trailing = re.search(r"\s([ABCE])\s*$", text.strip())
    if trailing and (not grades or grades[-1] != trailing.group(1)):
        # Avoid double-counting if already captured.
        if not grades or grades[-1] != trailing.group(1):
            # Only add if pattern looks like grade (letter after period or alone).
            if re.search(r"[.a-z]\s+([ABCE])\s*$", text.strip()) or re.search(
                r"\)\s+([ABCE])\s*$", text.strip()
            ):
                grades.append(trailing.group(1))
    # De-dupe while preserving order
    seen: set[str] = set()
    out: list[str] = []
    for g in grades:
        key = f"{g}:{len(out)}"
        # allow repeated grades (multi-clause) but collapse exact consecutive dupes
        if out and out[-1] == g:
            continue
        out.append(g)
        seen.add(key)
    return out


def _primary_grade(grades: list[str]) -> str | None:
    if not grades:
        return None
    if len(grades) == 1:
        return grades[0]
    # Prefer A if present as first clause grade; else join uniquely
    return grades[0]


def _normalize_rec_text(raw: str) -> str:
    text = _join_hyphen_breaks(raw)
    text = text.replace(_SOFT_HYPHEN, "")
    text = re.sub(r"\s+", " ", text).strip()
    # Drop trailing grade letters for clean recommendation_text display? Keep them
    # strip only standalone trailing grade markers after storing separately.
    text = re.sub(r"\s+([ABCE])(\s+[ABCE])*\s*$", "", text).strip()
    # Also remove mid-text single-letter grades that are ADA evidence markers
    # Pattern: word. A nextword -> keep punctuation, remove grade tokens carefully
    cleaned = re.sub(r"(?<=[.!?])\s+[ABCE](?=\s+[A-Z(])", "", text)
    cleaned = re.sub(r"\s+[ABCE](?=\s+(?:and|or|If|For|Individuals|In\b))", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or text


_METFORMIN_EGFR_SNIPPET = re.compile(
    r"(?:metformin[^.|]{0,220}(?:eGFR|estimated glomerular)[^.|]{0,160}"
    r"(?:<|≤)\s*30[^.|]{0,80}\.?)"
    r"|(?:(?:eGFR|estimated glomerular)[^.|]{0,120}(?:<|≤)\s*30[^.|]{0,120}metformin[^.|]{0,80}\.?)"
    r"|(?:metformin[^.|]{0,120}contraindicat[^.|]{0,120}(?:eGFR|30)[^.|]{0,80}\.?)"
    r"|(?:Contrai?ndicated with\s+eGFR\s*<\s*30[^.|]{0,40})",
    re.IGNORECASE,
)


def _collect_key_narrative_snippets(full_text: str) -> list[str]:
    """Pull clinically decisive dosing sentences that live outside numbered recs."""
    flat = _join_hyphen_breaks(full_text).replace(_SOFT_HYPHEN, "")
    flat = re.sub(r"\s+", " ", flat)
    snippets: list[str] = []
    for m in _METFORMIN_EGFR_SNIPPET.finditer(flat):
        snip = m.group(0).strip()
        if len(snip) >= 40:
            snippets.append(snip[:500])
    # Deduplicate overlaps
    unique: list[str] = []
    for s in snippets:
        if not any(s[:80] in u or u[:80] in s for u in unique):
            unique.append(s)
    return unique[:6]


def _rec_has_terminal_grade(accumulated_lines: list[str]) -> bool:
    joined = " ".join(accumulated_lines)
    return bool(re.search(r"(?:[.!?]|\))\s*[ABCE]\s*$", joined.strip()))


def _looks_like_rec_continuation(
    line: str, *, have_grade: bool, section_number: str
) -> bool:
    if not line:
        return True
    m = _REC_START.match(line)
    if m and m.group("section") == section_number:
        return False
    if _RECOMMENDATION_LABEL.match(line):
        return False
    if _REF_HEADING.match(line):
        return False
    if _ALL_CAPS_HEADING.match(line) and len(line) > 20:
        return False
    if line.lower().startswith("table ") or line.lower().startswith("figure "):
        return False
    if not have_grade:
        return True
    # After a grade, allow wrapped words and multi-clause graded statements.
    if line[0].islower():
        return True
    if re.match(
        r"^(and|or|If|For|Individuals|In\b|When|Monitor|Continue|Refer|"
        r"An ACE|A GLP|to |with |without |which |who |that |the |a |an )",
        line,
    ):
        return True
    return False


def parse_section_extracted(
    text: str,
    *,
    section_number: str,
    source_package: str,
    document_role: str = "clinical_guideline",
) -> list[AdaRecommendation]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    section_title = SECTION_TITLES.get(section_number, f"Section {section_number}")
    key_snippets = _collect_key_narrative_snippets(text)

    subsection_path: list[str] = []
    journal_page: str | None = None
    page_index = 0
    in_references = False

    blocks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    def flush_current() -> None:
        nonlocal current
        if current:
            blocks.append(current)
            current = None

    for i, raw in enumerate(lines):
        line = _clean_line(raw)
        pm = _PAGE_MARKER.match(line)
        if pm:
            journal_page = f"S{pm.group(1)}"
            page_index += 1
            continue

        if _REF_HEADING.match(line):
            in_references = True
            flush_current()
            continue
        if in_references:
            continue

        if _is_noise(line):
            continue

        if _RECOMMENDATION_LABEL.match(line):
            flush_current()
            continue

        m = _REC_START.match(line)
        if m and m.group("section") == section_number:
            flush_current()
            current = {
                "num": m.group("num"),
                "raw_lines": [raw],
                "lines": [line],
                "subsection_path": list(subsection_path),
                "page": page_index,
                "journal_page": journal_page,
                "start_line": i,
                "end_line": i,
            }
            continue

        if current is None:
            if _ALL_CAPS_HEADING.match(line) and "http" not in line.lower():
                subsection_path = [line.title() if line.isupper() else line]
            elif (
                _TITLE_HEADING.match(line)
                and len(line.split()) <= 12
                and not line.endswith(".")
                and not line.lower().startswith("table ")
                and not line.lower().startswith("figure ")
            ):
                if subsection_path:
                    subsection_path = [subsection_path[0], line]
                else:
                    subsection_path = [line]
            continue

        have_grade = _rec_has_terminal_grade(current["lines"])
        if not _looks_like_rec_continuation(
            line, have_grade=have_grade, section_number=section_number
        ):
            flush_current()
            if _ALL_CAPS_HEADING.match(line) and len(line) > 20:
                subsection_path = [line.title() if line.isupper() else line]
            continue

        current["raw_lines"].append(raw)
        current["lines"].append(line)
        current["end_line"] = i

    flush_current()

    recs: list[AdaRecommendation] = []
    for idx, block in enumerate(blocks):
        raw_text = _join_rec_lines(block["raw_lines"])
        grades = _extract_grades(raw_text)
        rec_text = _normalize_rec_text(raw_text)
        notes: list[str] = []
        if not grades:
            notes.append("missing_evidence_grade")

        start = block.get("end_line", block["start_line"]) + 1
        end = blocks[idx + 1]["start_line"] if idx + 1 < len(blocks) else len(lines)
        rationale_raw: list[str] = []
        for j in range(start, min(end, start + 180)):
            rl = _clean_line(lines[j])
            if not rl or _is_noise(rl) or _RECOMMENDATION_LABEL.match(rl):
                continue
            if _REF_HEADING.match(rl):
                break
            if _ALL_CAPS_HEADING.match(rl) and len(rl) > 20:
                continue
            rm = _REC_START.match(rl)
            if rm and rm.group("section") == section_number:
                break
            rationale_raw.append(lines[j])
        rationale = _join_rec_lines(rationale_raw)

        num = block["num"]
        if key_snippets and section_number in {"9", "11"}:
            if num.startswith(("9.10", "9.11", "11.7", "11.11")) or (
                "ckd" in rec_text.lower()
                or "egfr" in rec_text.lower()
                or "kidney" in rec_text.lower()
            ):
                for snip in key_snippets:
                    if snip.lower() not in rationale.lower():
                        rationale = (rationale + " " + snip).strip()
                        notes.append("attached_narrative_dosing_snippet")

        if len(rationale) > 3500:
            rationale = rationale[:3500].rsplit(" ", 1)[0] + "…"
            notes.append("rationale_truncated")

        table_refs = [f"Table {t}" for t in _TABLE_REF.findall(raw_text + " " + rationale)]
        figure_refs = [f"Figure {f}" for f in _FIG_REF.findall(raw_text + " " + rationale)]
        table_refs = list(dict.fromkeys(table_refs))
        figure_refs = list(dict.fromkeys(figure_refs))
        if "contraindicated with egfr" in rationale.lower() and "Table 9.2" not in table_refs:
            if section_number == "9":
                table_refs.append("Table 9.2")

        rec_id = f"ada-{EFFECTIVE_YEAR}-{block['num'].replace('.', '-')}"
        recs.append(
            AdaRecommendation(
                id=rec_id,
                organization="ADA",
                version=str(EFFECTIVE_YEAR),
                section_number=section_number,
                section_title=section_title,
                recommendation_number=block["num"],
                recommendation_text=rec_text,
                evidence_grade=_primary_grade(grades),
                evidence_grades=grades,
                subsection_path=block["subsection_path"],
                page=block["page"] or None,
                journal_page=block["journal_page"],
                source_package=source_package,
                document_role=document_role,
                rationale=rationale,
                table_refs=table_refs,
                figure_refs=figure_refs,
                extraction_notes=notes,
            )
        )

    return recs


def parse_package(package_dir: Path) -> list[AdaRecommendation]:
    meta_path = package_dir / "meta.json"
    extracted = package_dir / "extracted.txt"
    if not extracted.is_file():
        return []
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    stem = package_stem(package_dir)
    section = clinical_section_number(stem) or meta.get("section_number")
    if not section:
        return []
    if meta.get("document_role") and meta["document_role"] != "clinical_guideline":
        return []
    text = extracted.read_text(encoding="utf-8", errors="replace")
    return parse_section_extracted(
        text,
        section_number=str(section),
        source_package=package_dir.name,
        document_role=meta.get("document_role", "clinical_guideline"),
    )


def parse_all_clinical_packages(
    root: Path | None = None,
    *,
    sections: Iterable[str] | None = None,
) -> list[AdaRecommendation]:
    wanted = {str(s) for s in sections} if sections else None
    all_recs: list[AdaRecommendation] = []
    for package in list_ada_packages(root):
        stem = package_stem(package)
        section = clinical_section_number(stem)
        if section is None:
            continue
        if wanted is not None and section not in wanted:
            continue
        all_recs.extend(parse_package(package))
    return all_recs


def write_recommendations(
    records: list[AdaRecommendation],
    *,
    jsonl_path: Path | None = None,
    per_section: bool = True,
) -> Path:
    out = jsonl_path or RECOMMENDATIONS_JSONL
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec.to_dict(), ensure_ascii=False) + "\n")

    if per_section:
        by_section: dict[str, list[dict[str, Any]]] = {}
        for rec in records:
            by_section.setdefault(rec.section_number, []).append(rec.to_dict())
        for section, items in by_section.items():
            path = out.parent / f"ada_2026_section_{section.zfill(2)}_recommendations.json"
            path.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


def load_recommendations(jsonl_path: Path | None = None) -> list[dict[str, Any]]:
    path = jsonl_path or RECOMMENDATIONS_JSONL
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def extraction_quality_notes(section_number: str, text: str) -> dict[str, Any]:
    """Lightweight QA summary for evaluation reporting."""
    soft = text.count(_SOFT_HYPHEN)
    pages = len(_PAGE_MARKER.findall(text))
    tables = len(set(_TABLE_REF.findall(text)))
    figures = len(set(_FIG_REF.findall(text)))
    # Crude column-merge heuristic: many single-character lines in a short window
    lines = text.splitlines()
    single_char_runs = 0
    run = 0
    for ln in lines:
        if len(ln.strip()) <= 1:
            run += 1
            if run == 8:
                single_char_runs += 1
        else:
            run = 0
    return {
        "section_number": section_number,
        "soft_hyphen_count": soft,
        "journal_page_markers": pages,
        "unique_table_refs": tables,
        "unique_figure_refs": figures,
        "single_char_run_alerts": single_char_runs,
        "likely_column_or_figure_garble": single_char_runs > 0,
    }


def build_ada_2026_store(
    *,
    update_metas: bool = True,
    sections: Iterable[str] | None = None,
) -> dict[str, Any]:
    metas = update_all_package_metas() if update_metas else []
    records = parse_all_clinical_packages(sections=sections)
    path = write_recommendations(records)
    with_grades = sum(1 for r in records if r.evidence_grade)
    missing = sum(1 for r in records if "missing_evidence_grade" in r.extraction_notes)
    return {
        "packages_classified": len(metas) if metas else len(list_ada_packages()),
        "recommendations_path": str(path),
        "recommendations_count": len(records),
        "with_grades": with_grades,
        "missing_grades": missing,
        "by_section": {
            s: sum(1 for r in records if r.section_number == s)
            for s in sorted({r.section_number for r in records}, key=lambda x: int(x))
        },
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Classify ADA packages and parse recommendations.")
    parser.add_argument("--sections", nargs="*", help="Limit to section numbers (default: all clinical).")
    parser.add_argument("--skip-meta", action="store_true", help="Do not rewrite meta.json files.")
    args = parser.parse_args()
    summary = build_ada_2026_store(update_metas=not args.skip_meta, sections=args.sections)
    print(json.dumps(summary, indent=2))
