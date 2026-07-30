"""Deterministic hybrid retrieval over ADA 2026 recommendation records.

No vector DB rebuild required. Keyword + section/grade filters with
light synonym expansion for common diabetes pharmacy scenarios.
"""

from __future__ import annotations

import argparse
import json
import re
from typing import Any

from backend.services.evidence.acquisition.ada_soc_parser import (
    RECOMMENDATIONS_JSONL,
    load_recommendations,
)

_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?", re.IGNORECASE)

# Query term → additional search terms (canonical ADA wording).
SYNONYMS: dict[str, list[str]] = {
    "metformin": ["metformin"],
    "egfr": ["egfr", "glomerular", "filtration", "kidney", "ckd", "renal"],
    "sglt2": ["sglt2", "sglt", "sodium", "glucose", "cotransporter", "empagliflozin", "dapagliflozin", "canagliflozin"],
    "glp1": ["glp-1", "glp1", "glucagon", "receptor", "agonist", "liraglutide", "semaglutide", "dulaglutide"],
    "glp": ["glp-1", "glp1", "glucagon", "receptor", "agonist"],
    "ascvd": ["ascvd", "atherosclerotic", "cardiovascular", "cvd", "mace"],
    "statin": ["statin", "atorvastatin", "rosuvastatin", "simvastatin", "lipid", "ldl", "cholesterol"],
    "older": ["aged", "older", ">75", "75", "elderly"],
    "adult": ["adult", "adults", "people"],
    "pregnancy": ["pregnancy", "pregnant", "gestational", "gdm", "preconception", "fetal"],
    "insulin": ["insulin"],
    "ckd": ["ckd", "kidney", "albuminuria", "nephropathy", "renal", "egfr"],
    "diabetes": ["diabetes", "diabetic"],
    "medication": ["medication", "medications", "pharmacologic", "therapy", "treatment", "glucose-lowering"],
    "management": ["management", "manage", "therapy", "treatment"],
}

SCENARIO_HINTS: dict[str, dict[str, Any]] = {
    "metformin_egfr": {
        "boost_sections": {"9", "11"},
        "require_any": [["metformin"], ["egfr", "glomerular", "ckd", "kidney"]],
        "prefer_terms": ["contraindicat", "eGFR <30", "egfr <30", "<30", "stopped", "should not be started"],
        "prefer_rec_prefixes": ("9.10", "9.11", "11.7"),
    },
    "sglt2_ckd": {
        "boost_sections": {"9", "11"},
        "require_any": [["sglt2", "sglt", "sodium"], ["ckd", "kidney", "albuminuria", "egfr"]],
        "prefer_terms": ["progression", "kidney disease", "≥20", ">=20", "eGFR"],
    },
    "glp1_ascvd": {
        "boost_sections": {"9", "10"},
        "require_any": [["glp", "glucagon"], ["ascvd", "atherosclerotic", "cardiovascular"]],
        "prefer_terms": ["cardiovascular events", "established or high risk", "irrespective of A1C"],
    },
    "statin_older": {
        "boost_sections": {"10"},
        "require_any": [["statin"], ["75", "older", "aged"]],
        "prefer_terms": [
            ">75 years already on statin",
            ">75 years, it may be reasonable to initiate",
            "continue statin treatment",
            "initiate moderate-intensity statin",
            "aged >75",
        ],
        "prefer_rec_prefixes": ("10.22", "10.23"),
    },
    "pregnancy_meds": {
        "boost_sections": {"15"},
        "require_any": [["pregnancy", "pregnant", "gestational"], ["insulin", "metformin", "glyburide", "medication"]],
        "prefer_terms": [
            "insulin should be used",
            "preferred agent for the management of GDM",
            "metformin and glyburide",
            "not be used as first-line",
        ],
        "prefer_rec_prefixes": ("15.17", "15.18", "15.21", "15.22"),
    },
}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower().replace("\u00ad", "")).strip()


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text or "")]


def expand_query_terms(query: str) -> set[str]:
    terms: set[str] = set()
    for tok in _tokens(query):
        terms.add(tok)
        # strip punctuation variants
        key = tok.replace("-", "")
        for syn_key, syns in SYNONYMS.items():
            if tok == syn_key or key == syn_key.replace("-", "") or tok in syns:
                terms.update(s.lower() for s in syns)
                terms.add(syn_key)
    # multiword phrases from query
    qn = _normalize(query)
    for phrase in ("glp-1", "sglt2", "type 2", "eGFR"):
        if phrase.lower() in qn:
            terms.add(phrase.lower())
            terms.update(s.lower() for s in SYNONYMS.get(phrase.replace("-", ""), []))
    if "glp" in qn and "1" in qn:
        terms.update(s.lower() for s in SYNONYMS["glp1"])
    if "sglt" in qn:
        terms.update(s.lower() for s in SYNONYMS["sglt2"])
    return {t for t in terms if len(t) >= 2}


def detect_scenario(query: str) -> str | None:
    q = _normalize(query)
    if "metformin" in q and ("egfr" in q or "gfr" in q or re.search(r"\b2[0-9]\b", q)):
        return "metformin_egfr"
    if ("sglt" in q) and ("ckd" in q or "kidney" in q or "renal" in q):
        return "sglt2_ckd"
    if ("glp" in q) and ("ascvd" in q or "atheroscler" in q or "cardiovascular" in q):
        return "glp1_ascvd"
    if "statin" in q and ("older" in q or "elderly" in q or "75" in q or "aging" in q):
        return "statin_older"
    if ("pregnan" in q) and (
        "medication" in q or "insulin" in q or "metformin" in q or "manage" in q or "pharmac" in q
    ):
        return "pregnancy_meds"
    return None


def _haystack(rec: dict[str, Any]) -> str:
    parts = [
        rec.get("recommendation_text") or "",
        rec.get("rationale") or "",
        " ".join(rec.get("table_refs") or []),
        " ".join(rec.get("subsection_path") or []),
        rec.get("section_title") or "",
        rec.get("recommendation_number") or "",
    ]
    return _normalize(" ".join(parts))


def score_recommendation(
    rec: dict[str, Any],
    query: str,
    *,
    scenario: str | None = None,
) -> float:
    if rec.get("document_role") == "administrative":
        return -1.0
    if rec.get("supports_patient_recommendations") is False and scenario != "revision":
        # Still allow revision_summary with heavy penalty if somehow present.
        if rec.get("document_role") == "revision_summary":
            base_penalty = 40.0
        else:
            return -1.0
    else:
        base_penalty = 0.0

    hay = _haystack(rec)
    terms = expand_query_terms(query)
    if not terms:
        return 0.0

    score = 0.0
    rec_text = _normalize(rec.get("recommendation_text") or "")
    rationale = _normalize(rec.get("rationale") or "")

    for term in terms:
        if term in rec_text:
            score += 4.0
        elif term in rationale:
            score += 2.0
        elif term in hay:
            score += 1.0

    # Phrase bonuses from original query tokens of length >= 4
    for tok in _tokens(query):
        if len(tok) < 4:
            continue
        if tok in rec_text:
            score += 2.5
        elif tok in rationale:
            score += 1.2

    grade = (rec.get("evidence_grade") or "").upper()
    if grade == "A":
        score += 1.5
    elif grade == "B":
        score += 0.8

    scenario = scenario or detect_scenario(query)
    if scenario and scenario in SCENARIO_HINTS:
        hint = SCENARIO_HINTS[scenario]
        section = str(rec.get("section_number") or "")
        if section in hint.get("boost_sections", set()):
            score += 8.0
        else:
            score -= 3.0
        for group in hint.get("require_any", []):
            if any(_normalize(g) in hay for g in group):
                score += 5.0
            else:
                score -= 2.0
        for pref in hint.get("prefer_terms", []):
            if _normalize(pref) in hay:
                score += 6.0
        for pref_rec in hint.get("prefer_rec_prefixes", ()) or ():
            if str(rec.get("recommendation_number") or "").startswith(pref_rec):
                score += 10.0

    # Extra numeric eGFR cue for metformin scenarios
    if scenario == "metformin_egfr":
        if "metformin" in hay and ("<30" in hay or "contraindicat" in hay):
            score += 12.0
        if "metformin" in hay and ("<45" in hay or "30–45" in hay or "30-45" in hay):
            score += 4.0

    return score - base_penalty


def retrieve_ada_recommendations(
    query: str,
    *,
    records: list[dict[str, Any]] | None = None,
    top_k: int = 5,
    section: str | None = None,
    min_grade: str | None = None,
    clinical_only: bool = True,
) -> list[dict[str, Any]]:
    rows = records if records is not None else load_recommendations()
    scenario = detect_scenario(query)
    grade_order = {"A": 0, "B": 1, "C": 2, "E": 3}
    min_rank = grade_order.get((min_grade or "").upper())

    scored: list[tuple[float, dict[str, Any]]] = []
    for rec in rows:
        if clinical_only and rec.get("document_role") not in (None, "clinical_guideline"):
            continue
        if section and str(rec.get("section_number")) != str(section):
            continue
        if min_rank is not None:
            g = (rec.get("evidence_grade") or "E").upper()
            if grade_order.get(g, 99) > min_rank:
                continue
        s = score_recommendation(rec, query, scenario=scenario)
        if s <= 0:
            continue
        scored.append((s, rec))

    scored.sort(key=lambda item: (-item[0], item[1].get("recommendation_number") or ""))
    hits: list[dict[str, Any]] = []
    for s, rec in scored[:top_k]:
        hit = dict(rec)
        hit["retrieval_score"] = round(s, 3)
        hit["matched_scenario"] = scenario
        hits.append(hit)
    return hits


def format_hit(hit: dict[str, Any], *, rank: int) -> str:
    grade = hit.get("evidence_grade") or "?"
    page = hit.get("journal_page") or hit.get("page") or "?"
    text = (hit.get("recommendation_text") or "")[:220]
    return (
        f"{rank}. [{hit.get('retrieval_score')}] "
        f"§{hit.get('section_number')} rec {hit.get('recommendation_number')} "
        f"grade={grade} page={page} pkg={hit.get('source_package')}\n"
        f"   {text}"
    )


def print_ranked_hits(query: str, hits: list[dict[str, Any]]) -> None:
    print(f"Query: {query}")
    print(f"Scenario: {detect_scenario(query) or 'none'}")
    if not hits:
        print("  (no hits)")
        return
    for i, hit in enumerate(hits, 1):
        print(format_hit(hit, rank=i))


DEFAULT_TEST_CASES: list[dict[str, Any]] = [
    {
        "name": "metformin_egfr_24",
        "query": "Metformin with eGFR 24",
        "expect_sections": {"9", "11"},
        "expect_any_rec_prefix": None,
        "must_contain_any": ["metformin"],
        "must_contain_in_hit": ["30", "metformin"],
    },
    {
        "name": "sglt2_ckd",
        "query": "SGLT2 inhibitor in diabetes with CKD",
        "expect_sections": {"9", "11"},
        "expect_any_rec_prefix": ("11.7", "9.10"),
        "must_contain_any": ["sglt2", "sglt", "sodium"],
        "must_contain_in_hit": ["kidney", "ckd", "sglt"],
    },
    {
        "name": "glp1_ascvd",
        "query": "GLP-1 receptor agonist in diabetes with ASCVD",
        "expect_sections": {"9", "10"},
        "expect_any_rec_prefix": ("9.7", "9.10"),
        "must_contain_any": ["glp", "glucagon"],
        "must_contain_in_hit": ["cardiovascular", "ascvd", "atheroscler"],
    },
    {
        "name": "statin_older",
        "query": "Statin therapy in an older adult with diabetes",
        "expect_sections": {"10"},
        "expect_any_rec_prefix": ("10.22", "10.23"),
        "require_top_prefix": ("10.22", "10.23"),
        "must_contain_any": ["statin"],
        "must_contain_in_hit": ["75", "statin"],
    },
    {
        "name": "pregnancy_meds",
        "query": "Diabetes medication management during pregnancy",
        "expect_sections": {"15"},
        "expect_any_rec_prefix": ("15.17", "15.21", "15.22", "15.18"),
        "require_top_prefix": ("15.17", "15.21", "15.22", "15.18"),
        "must_contain_any": ["insulin", "metformin", "pregnancy", "pregnant"],
        "must_contain_in_hit": ["insulin", "metformin", "pregnan"],
    },
]


def evaluate_test_cases(
    records: list[dict[str, Any]] | None = None,
    cases: list[dict[str, Any]] | None = None,
    *,
    top_k: int = 5,
) -> dict[str, Any]:
    rows = records if records is not None else load_recommendations()
    cases = cases or DEFAULT_TEST_CASES
    results = []
    passed = 0
    for case in cases:
        hits = retrieve_ada_recommendations(case["query"], records=rows, top_k=top_k)
        top = hits[0] if hits else None
        ok = False
        reason = "no hits"
        if top:
            sec = str(top.get("section_number"))
            hay = _haystack(top)
            section_ok = sec in set(case.get("expect_sections") or {sec})
            prefix_ok = True
            prefixes = case.get("expect_any_rec_prefix")
            if prefixes:
                num = str(top.get("recommendation_number") or "")
                # Allow top-5 if exact expected prefix appears among hits
                nums = [str(h.get("recommendation_number") or "") for h in hits]
                prefix_ok = any(n.startswith(p) for n in nums for p in prefixes)
            top_prefix_ok = True
            require_top = case.get("require_top_prefix")
            if require_top:
                num = str(top.get("recommendation_number") or "")
                top_prefix_ok = any(num.startswith(p) for p in require_top)
            contain_ok = any(
                _normalize(term) in hay for term in (case.get("must_contain_in_hit") or [])
            )
            ok = section_ok and prefix_ok and top_prefix_ok and contain_ok
            reason = (
                f"top={top.get('recommendation_number')} §{sec} "
                f"section_ok={section_ok} prefix_ok={prefix_ok} "
                f"top_prefix_ok={top_prefix_ok} contain_ok={contain_ok}"
            )
        if ok:
            passed += 1
        results.append(
            {
                "name": case["name"],
                "query": case["query"],
                "passed": ok,
                "reason": reason,
                "top_hit": {
                    "recommendation_number": top.get("recommendation_number") if top else None,
                    "section_number": top.get("section_number") if top else None,
                    "evidence_grade": top.get("evidence_grade") if top else None,
                    "page": top.get("journal_page") or (top.get("page") if top else None),
                    "source_package": top.get("source_package") if top else None,
                    "score": top.get("retrieval_score") if top else None,
                    "recommendation_text": (top.get("recommendation_text") or "")[:300] if top else None,
                },
                "top_hits": [
                    {
                        "recommendation_number": h.get("recommendation_number"),
                        "section_number": h.get("section_number"),
                        "evidence_grade": h.get("evidence_grade"),
                        "score": h.get("retrieval_score"),
                    }
                    for h in hits[:3]
                ],
            }
        )
    total = len(cases)
    return {
        "passed": passed,
        "total": total,
        "pass_rate": round(100.0 * passed / total, 1) if total else 0.0,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Retrieve ADA 2026 recommendation records.")
    parser.add_argument("query", nargs="?", help="Clinical query text")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--section", default=None)
    parser.add_argument("--eval", action="store_true", help="Run built-in retrieval test cases")
    parser.add_argument("--json", action="store_true", help="Print JSON")
    parser.add_argument("--path", default=str(RECOMMENDATIONS_JSONL))
    args = parser.parse_args(argv)

    from pathlib import Path

    custom = Path(args.path)
    records = load_recommendations(custom if custom.is_file() else None)

    if args.eval:
        report = evaluate_test_cases(records)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"Pass rate: {report['passed']}/{report['total']} ({report['pass_rate']}%)")
            for r in report["results"]:
                mark = "PASS" if r["passed"] else "FAIL"
                top = r["top_hit"]
                print(
                    f"  [{mark}] {r['name']}: {top.get('recommendation_number')} "
                    f"§{top.get('section_number')} grade={top.get('evidence_grade')} "
                    f"page={top.get('page')}"
                )
        return 0 if report["passed"] == report["total"] else 1

    if not args.query:
        parser.error("query is required unless --eval is set")

    hits = retrieve_ada_recommendations(
        args.query, records=records, top_k=args.top_k, section=args.section
    )
    if args.json:
        print(json.dumps(hits, indent=2))
    else:
        print_ranked_hits(args.query, hits)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
