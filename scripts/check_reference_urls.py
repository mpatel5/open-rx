#!/usr/bin/env python3
"""Audit OpenRx reference URLs for diligence.

Checks:
1. Malformed / truncated URLs
2. Penn proxy URLs (must not ship)
3. Curated catalog HTTP reachability
4. PubMed PMIDs via NCBI E-utilities

Usage:
  PYTHONPATH=. python scripts/check_reference_urls.py
  PYTHONPATH=. python scripts/check_reference_urls.py --full-http
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
URL_RE = re.compile(r"https?://[^\s\"'<>\]]+", re.I)

CURATED_GLOBS = [
    "data/reference/guideline_routes/*.json",
    "data/reference/interactions/curated_drug_interactions.json",
    "data/reference/contraindications/critical_contraindication_rules.json",
    "data/reference/therapeutic_alternatives/therapeutic_alternatives.json",
    "data/reference/geriatric/*.json",
    "data/reference/deprescribing/*.json",
    "backend/services/reports/evidence_objects.py",
    "backend/services/evidence/guidelines_crawler.py",
]


def _collect_urls() -> dict[str, list[str]]:
    by_url: dict[str, list[str]] = {}

    def add(url: str, loc: str) -> None:
        url = url.rstrip(".,);]")
        by_url.setdefault(url, [])
        if loc not in by_url[url] and len(by_url[url]) < 5:
            by_url[url].append(loc)

    for path in ROOT.glob("data/reference/**/*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue

        def walk(obj, trail: str = "") -> None:
            if isinstance(obj, dict):
                for key, value in obj.items():
                    next_trail = f"{trail}.{key}" if trail else key
                    if key in {"reference_url", "url", "source_url", "link"} and isinstance(value, str):
                        if value.startswith("http"):
                            add(value, f"{path.relative_to(ROOT)}:{next_trail}")
                    else:
                        walk(value, next_trail)
            elif isinstance(obj, list):
                for idx, item in enumerate(obj):
                    walk(item, f"{trail}[{idx}]")

        walk(data)

    for rel in [
        "backend/services/reports/evidence_objects.py",
        "backend/services/evidence/guidelines_crawler.py",
    ]:
        path = ROOT / rel
        if not path.exists():
            continue
        for match in URL_RE.finditer(path.read_text(encoding="utf-8", errors="replace")):
            add(match.group(0), rel)

    return by_url


def _is_curated(locs: list[str]) -> bool:
    curated_markers = (
        "guideline_optimizer_rules.json",
        "curated_drug_interactions.json",
        "critical_contraindication_rules.json",
        "therapeutic_alternatives.json",
        "geriatric_safety_rules.json",
        "deprescribing_rules.json",
        "evidence_objects.py",
        "guidelines_crawler.py",
    )
    return any(any(marker in loc for marker in curated_markers) for loc in locs)


def classify(by_url: dict[str, list[str]]) -> dict:
    malformed = []
    proxy = []
    curated = []
    other = []
    for url, locs in by_url.items():
        parsed = None
        try:
            parsed = urlparse(url)
        except Exception:
            malformed.append({"url": url, "locs": locs, "reason": "unparseable"})
            continue
        host = (parsed.netloc or "").lower()
        if (
            not parsed.scheme.startswith("http")
            or not host
            or "." not in host
            or host.endswith("-")
            or re.search(r"https?://[^\s]*-$", url)
            or " " in url
        ):
            malformed.append({"url": url, "locs": locs, "reason": "malformed"})
            continue
        if "proxy.library" in host or host.endswith(".proxy.library.upenn.edu"):
            proxy.append({"url": url, "locs": locs})
            continue
        if _is_curated(locs):
            curated.append(url)
        else:
            other.append(url)
    return {
        "malformed": malformed,
        "proxy": proxy,
        "curated": curated,
        "other": other,
    }


def check_http(urls: list[str]) -> list[dict]:
    import httpx

    rows = []
    headers = {
        "User-Agent": "OpenRxReferenceChecker/1.0 (+diligence audit)",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    with httpx.Client(timeout=20.0, headers=headers, follow_redirects=True) as client:
        for url in urls:
            try:
                response = client.get(url)
                ok = 200 <= response.status_code < 400
                rows.append({
                    "url": url,
                    "status": response.status_code,
                    "ok": ok,
                    "final_url": str(response.url),
                    "error": None,
                })
            except Exception as exc:  # noqa: BLE001
                rows.append({
                    "url": url,
                    "status": None,
                    "ok": False,
                    "final_url": None,
                    "error": f"{type(exc).__name__}: {exc}",
                })
    return rows


def check_pubmed(by_url: dict[str, list[str]]) -> dict:
    import httpx

    pmids = []
    for url in by_url:
        match = re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", url)
        if match:
            pmids.append(match.group(1))
    pmids = list(dict.fromkeys(pmids))
    invalid = [pmid for pmid in pmids if pmid == "0"]
    checkable = [pmid for pmid in pmids if pmid != "0"]
    missing: list[str] = []
    headers = {"User-Agent": "OpenRxReferenceChecker/1.0 (mailto:openrx@local)"}
    with httpx.Client(timeout=30.0, headers=headers) as client:
        for idx in range(0, len(checkable), 200):
            chunk = checkable[idx: idx + 200]
            ids = ",".join(chunk)
            endpoint = (
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
                f"?db=pubmed&id={ids}&retmode=json"
            )
            response = client.get(endpoint)
            response.raise_for_status()
            result = (response.json() or {}).get("result") or {}
            for pmid in chunk:
                entry = result.get(pmid) or {}
                if entry.get("error") or not entry.get("title"):
                    missing.append(pmid)
            time.sleep(0.34)
    return {
        "unique_pmids": len(pmids),
        "invalid_pmids": invalid,
        "missing_pmids": missing,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--full-http",
        action="store_true",
        help="HTTP-check curated URLs (recommended). Without this, only static classification runs.",
    )
    parser.add_argument(
        "--pubmed",
        action="store_true",
        help="Validate PubMed PMIDs via NCBI E-utilities.",
    )
    args = parser.parse_args()

    by_url = _collect_urls()
    buckets = classify(by_url)
    print(f"unique_urls={len(by_url)}")
    print(f"malformed={len(buckets['malformed'])}")
    print(f"penn_proxy={len(buckets['proxy'])}")
    print(f"curated={len(buckets['curated'])}")
    print(f"other={len(buckets['other'])}")

    if buckets["malformed"]:
        print("\nMALFORMED (sample):")
        for row in buckets["malformed"][:15]:
            print(f"  {row['url']}")
            print(f"    {row['locs'][0]}")

    if buckets["proxy"]:
        print("\nPENN PROXY (must not ship):")
        for row in buckets["proxy"]:
            print(f"  {row['url']}")

    http_rows = []
    if args.full_http:
        print("\nHTTP checking curated URLs...")
        http_rows = check_http(buckets["curated"])
        fails = [row for row in http_rows if not row["ok"]]
        print(f"curated_http_ok={sum(1 for row in http_rows if row['ok'])} fail={len(fails)}")
        for row in fails:
            print(f"  FAIL {row.get('status')} {row['url']}")
            if row.get("error"):
                print(f"    {row['error']}")

    pubmed = {}
    if args.pubmed:
        print("\nValidating PubMed PMIDs via E-utilities...")
        pubmed = check_pubmed(by_url)
        print(
            f"pmids={pubmed['unique_pmids']} invalid={len(pubmed['invalid_pmids'])} "
            f"missing={len(pubmed['missing_pmids'])}"
        )
        if pubmed["invalid_pmids"]:
            print(f"  invalid: {pubmed['invalid_pmids'][:10]}")
        if pubmed["missing_pmids"]:
            print(f"  missing: {pubmed['missing_pmids'][:20]}")

    report = {
        "unique_urls": len(by_url),
        "malformed": buckets["malformed"],
        "proxy": buckets["proxy"],
        "curated_urls": buckets["curated"],
        "http": http_rows,
        "pubmed": pubmed,
    }
    out = Path("/tmp/openrx_reference_url_audit.json")
    out.write_text(json.dumps(report, indent=2))
    print(f"\nwrote {out}")

    hard_fail = bool(buckets["proxy"]) or any(
        row.get("status") in {404, 410} for row in http_rows
    )
    return 1 if hard_fail else 0


if __name__ == "__main__":
    sys.exit(main())
