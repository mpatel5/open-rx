#!/usr/bin/env python3
"""Download IDSA practice guideline PDFs into governed Guidelines/ intake.

Fetches direct PDFs from idsociety.org when available. For journal DOI links,
attempts open-access resolution (Unpaywall) one guideline at a time.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from backend.paths import PROJECT_ROOT

BASE = "https://www.idsociety.org"
LIST_URL = f"{BASE}/practice-guideline/all-practice-guidelines/"
CATALOG_PATH = PROJECT_ROOT / "data" / "mappings" / "idsa_guideline_pdf_catalog.json"
MANIFEST_PATH = PROJECT_ROOT / "data" / "mappings" / "idsa_guideline_download_manifest.json"
SEQUENTIAL_MANIFEST_PATH = (
    PROJECT_ROOT / "data" / "mappings" / "idsa_guideline_sequential_manifest.json"
)
GUIDELINES_ROOT = PROJECT_ROOT / "Guidelines" / "infectious" / "idsa"
UNPAYWALL_EMAIL = "evidence-acquisition@openrx.local"

USER_AGENT = "OpenRx-EvidenceAcquisition/1.0 (+authorized-direct-pdf; idsociety.org only)"
TIMEOUT = 45
RATE_LIMIT_S = 0.4

PRIMARY_OVERRIDES: dict[str, str] = {
    "/practice-guideline/community-acquired-pneumonia-cap-in-adults/": (
        "/globalassets/idsa/practice-guidelines/community-acquired-pneumonia-in-adults/"
        "cap-clinical-pathway-final-online.pdf"
    ),
    "/practice-guideline/amr-guidance/": (
        "/globalassets/idsa/practice-guidelines/amr-guidance/4.0/amr-guidance-4.0.pdf"
    ),
    "/practice-guideline/covid-19-guideline-treatment-and-management/": (
        "/globalassets/idsa/practice-guidelines/covid-19/treatment/"
        "idsa-covid-19-gl-tx-and-mgmt-v11.0.0.pdf"
    ),
    "/practice-guideline/covid-19-guideline-diagnostics/": (
        "/globalassets/idsa/practice-guidelines/covid-19/diagnostics/idsa-covid-19-gl-dx-v3.0.0.pdf"
    ),
    "/practice-guideline/covid-19-guideline-antigen-testing/": (
        "/globalassets/idsa/practice-guidelines/covid-19/antigen-testing/"
        "idsa-covid-19-gl-ag-testing-v2.0.0.pdf"
    ),
    "/practice-guideline/covid-19-guideline-serology/": (
        "/globalassets/idsa/practice-guidelines/covid-19/serology/idsa-covid-19-gl-serology-v1.02.pdf"
    ),
    "/practice-guideline/covid-19-guideline-infection-prevention/": (
        "/globalassets/idsa/practice-guidelines/covid-19/infection-prevention/"
        "idsa-covid-19-gl-ip-v2.0.0.pdf"
    ),
    "/practice-guideline/complicated-urinary-tract-infections/": (
        "/globalassets/idsa/practice-guidelines/cuti/introduction-and-methods-manuscript.pdf"
    ),
    "/practice-guideline/Seasonal-RTI-Vaccinations-in-Immunocompromised-Patients/": (
        "/globalassets/idsa/practice-guidelines/vaccine-gl/covid-19-supplemental-material_10.17.25.pdf"
    ),
    "/practice-guideline/2026-idsa-clinical-practice-guidelines-on-prevention-of-invasive-aspergillosis-in-adult-solid-organ-transplant-recipients/": (
        "/globalassets/idsa/practice-guidelines/asper-2026/asppx-lung-heart-manuscript.pdf"
    ),
    "/practice-guideline/prevention-and-treatment-of-opportunistic-infections-among-adults-and-adolescents/": (
        "/contentassets/7ab3d1e72a9d4868be6d6c2c2553818e/adult_oi.pdf"
    ),
    "/practice-guideline/prevention-and-treatment-of-opportunistic-infections-among-children-with-hiv/": (
        "/contentassets/7c02cfbffbce475ab489c2d568535532/oi_guidelines_pediatrics.pdf"
    ),
    "/practice-guideline/iv-catheter/": (
        "/globalassets/idsa/practice-guidelines/2009-idsa_crbsi-.pdf"
    ),
    "/practice-guideline/treatment-of-drug-resistant-tb/": (
        "/globalassets/idsa/practice-guidelines/treatment-of-drug-resistant-tb/executive_summary.pdf"
    ),
    "/practice-guideline/implementing-an-asp/": (
        "/globalassets/idsa/practice-guidelines/2016-idsa_asp.pdf"
    ),
    "/practice-guideline/hepatitis-b/": (
        "/globalassets/idsa/practice-guidelines/chronic_hep_b_update_2009-8_24_2009.pdf"
    ),
    "/practice-guideline/lyme-disease/": (
        "/globalassets/idsa/practice-guidelines/lyme/idsa_aan_acr-lyme-disease-guideline---clinician-summary.pdf"
    ),
    "/practice-guideline/sisidsa-guidelines-on-diagnosing-and-managing-complicated-intra-abdominal-infections-in-adults-and-children-archived/": (
        "/globalassets/idsa/practice-guidelines/iai-2024/50-2-133.pdf"
    ),
}

SKIP_PARTIAL_ONLY = {
    "/practice-guideline/intra-abdominal-infections/",
    "/practice-guideline/histoplasmosis-2025/",
    "/practice-guideline/streptococcal-pharyngitis2/",
    "/practice-guideline/community-acquired-pneumonia-in-infants-and-children/",
    "/practice-guideline/community-acquired-pneumonia-cap-in-adults/",
}


@dataclass(frozen=True)
class DownloadPlan:
    path: str
    title: str
    slug: str
    pdf_url: str
    destination: Path


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slug_from_path(path: str) -> str:
    slug = path.strip("/").split("/")[-1]
    slug = re.sub(r"[^a-z0-9]+", "_", slug.lower()).strip("_")
    return slug[:90]


def clean_pdf_url(url: str) -> str:
    return url.split("#")[0].split("?")[0]


def is_idsa_hosted(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return host.endswith("idsociety.org")


def score_pdf(url: str) -> int:
    name = unquote(urlparse(clean_pdf_url(url)).path.split("/")[-1]).lower()
    score = 0
    if re.search(r"v\d+\.\d+", name):
        score += 3
    if any(k in name for k in ("guidance", "guideline", "manuscript", "executive_summary", "clinical-pathway")):
        score += 5
    if "amr-guidance" in name or "idsa-covid-19-gl-" in name:
        score += 4
    if name in {"adult_oi.pdf", "oi_guidelines_pediatrics.pdf"}:
        score += 6
    if "figure" in name or "tables-and-figures" in name:
        score -= 4
    if "supplement" in name and "manuscript" not in name:
        score -= 2
    return score


def crawl_catalog(session: requests.Session) -> list[dict[str, Any]]:
    if CATALOG_PATH.exists():
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        return data["entries"]

    html = session.get(LIST_URL, timeout=TIMEOUT).text
    soup = BeautifulSoup(html, "html.parser")
    paths = sorted(
        {
            a["href"].rstrip("/") + "/"
            for a in soup.find_all("a", href=True)
            if a["href"].startswith("/practice-guideline/") and a["href"].count("/") >= 3
        }
    )
    paths = [
        p
        for p in paths
        if not any(
            x in p
            for x in (
                "all-practice-guidelines",
                "practice-guidelines/",
                "draft-folder",
                "login",
                "clinical-practice-guidelines-development",
            )
        )
    ]
    entries: list[dict[str, Any]] = []
    for path in paths:
        url = urljoin(BASE, path)
        response = session.get(url, timeout=TIMEOUT)
        response.raise_for_status()
        page = BeautifulSoup(response.text, "html.parser")
        title = page.find("h1").get_text(" ", strip=True) if page.find("h1") else path
        pdfs = []
        dois = set()
        for anchor in page.find_all("a", href=True):
            href = anchor["href"].strip()
            if ".pdf" in href.lower():
                pdfs.append(urljoin(BASE, href) if href.startswith("/") else href)
            if "doi.org" in href:
                dois.add(href)
        idsa_pdfs = sorted({clean_pdf_url(p) for p in pdfs if is_idsa_hosted(p)})
        entries.append(
            {
                "path": path,
                "title": title,
                "idsa_pdfs": idsa_pdfs,
                "doi_count": len(dois),
            }
        )
        time.sleep(RATE_LIMIT_S)
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(
        json.dumps(
            {
                "generated_at": utc_now_iso(),
                "pages": len(entries),
                "entries": entries,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return entries


def choose_primary_pdf(path: str, pdfs: list[str]) -> str | None:
    if path in SKIP_PARTIAL_ONLY:
        return None
    if path in PRIMARY_OVERRIDES:
        return urljoin(BASE, PRIMARY_OVERRIDES[path])
    if not pdfs:
        return None
    return max(pdfs, key=score_pdf)


def build_plans(entries: list[dict[str, Any]]) -> tuple[list[DownloadPlan], list[dict[str, Any]]]:
    plans: list[DownloadPlan] = []
    skipped: list[dict[str, Any]] = []
    for entry in entries:
        path = entry["path"]
        pdfs = entry.get("idsa_pdfs") or []
        primary = choose_primary_pdf(path, pdfs)
        slug = slug_from_path(path)
        destination = GUIDELINES_ROOT / slug / "source.pdf"

        if primary is None:
            skipped.append(
                {
                    "path": path,
                    "title": entry.get("title"),
                    "status": "skipped_journal_or_partial",
                    "notes": "No suitable IDSA-hosted primary PDF; likely journal DOI only or partial supplements.",
                    "doi_count": entry.get("doi_count", 0),
                }
            )
            continue

        if destination.exists():
            skipped.append(
                {
                    "path": path,
                    "title": entry.get("title"),
                    "status": "skipped_already_present",
                    "destination": str(destination.relative_to(PROJECT_ROOT)),
                }
            )
            continue

        plans.append(
            DownloadPlan(
                path=path,
                title=entry.get("title") or slug,
                slug=slug,
                pdf_url=primary,
                destination=destination,
            )
        )
    return plans, skipped


def try_download_pdf(session: requests.Session, url: str) -> tuple[bytes | None, str | None]:
    response = session.get(url, timeout=TIMEOUT)
    if response.status_code != 200:
        return None, f"HTTP {response.status_code}"
    content_type = response.headers.get("content-type", "").lower()
    body = response.content
    if "application/pdf" in content_type or body.startswith(b"%PDF"):
        return body, None
    return None, f"Not a PDF ({content_type or 'unknown'})"


def normalize_doi(url: str) -> str:
    return url.replace("https://doi.org/", "").strip().lower()


def try_unpaywall_pdf_url(session: requests.Session, doi_url: str) -> str | None:
    doi = normalize_doi(doi_url)
    response = session.get(
        f"https://api.unpaywall.org/v2/{doi}",
        params={"email": UNPAYWALL_EMAIL},
        timeout=TIMEOUT,
    )
    if response.status_code != 200:
        return None
    payload = response.json()
    location = payload.get("best_oa_location") or {}
    return location.get("url_for_pdf") or location.get("url")


def try_download_any_pdf(session: requests.Session, url: str) -> tuple[bytes | None, str | None]:
    body, reason = try_download_pdf(session, url)
    if body is not None:
        return body, None

    response = session.get(url, timeout=TIMEOUT, allow_redirects=True)
    if response.status_code != 200:
        return None, reason or f"HTTP {response.status_code}"
    content_type = response.headers.get("content-type", "").lower()
    if "application/pdf" in content_type or response.content.startswith(b"%PDF"):
        return response.content, None

    soup = BeautifulSoup(response.text, "html.parser")
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        label = anchor.get_text(" ", strip=True).lower()
        if ".pdf" in href.lower() or label in {"pdf", "download pdf", "full text pdf"}:
            pdf_url = urljoin(response.url, href)
            nested_body, nested_reason = try_download_pdf(session, pdf_url)
            if nested_body is not None:
                return nested_body, None
            if nested_reason and nested_reason != reason:
                reason = nested_reason
    return None, reason or "No PDF found at URL"


def save_plan_pdf(plan: DownloadPlan, body: bytes, *, source: str) -> dict[str, Any]:
    plan.destination.parent.mkdir(parents=True, exist_ok=True)
    plan.destination.write_bytes(body)
    return {
        "path": plan.path,
        "title": plan.title,
        "slug": plan.slug,
        "pdf_url": plan.pdf_url,
        "destination": str(plan.destination.relative_to(PROJECT_ROOT)),
        "sha256": sha256_bytes(body),
        "bytes": len(body),
        "status": "downloaded",
        "source": source,
        "migration_timestamp": utc_now_iso(),
    }


def sequential_plan_from_catalog_entry(entry: dict[str, Any]) -> DownloadPlan | None:
    path = entry["path"]
    slug = slug_from_path(path)
    destination = GUIDELINES_ROOT / slug / "source.pdf"
    if destination.exists():
        return None
    pdfs = entry.get("idsa_pdfs") or []
    primary = choose_primary_pdf(path, pdfs)
    if primary:
        return DownloadPlan(
            path=path,
            title=entry.get("title") or slug,
            slug=slug,
            pdf_url=primary,
            destination=destination,
        )
    return DownloadPlan(
        path=path,
        title=entry.get("title") or slug,
        slug=slug,
        pdf_url="",
        destination=destination,
    )


def download_one_sequential(
    session: requests.Session,
    entry: dict[str, Any],
    *,
    dry_run: bool,
) -> dict[str, Any]:
    path = entry["path"]
    title = entry.get("title") or path
    slug = slug_from_path(path)
    destination = GUIDELINES_ROOT / slug / "source.pdf"
    rel_dest = str(destination.relative_to(PROJECT_ROOT))

    if destination.exists():
        return {
            "path": path,
            "title": title,
            "slug": slug,
            "destination": rel_dest,
            "status": "skipped_already_present",
        }

    plan = sequential_plan_from_catalog_entry(entry)
    if plan is None:
        return {
            "path": path,
            "title": title,
            "slug": slug,
            "destination": rel_dest,
            "status": "skipped_already_present",
        }

    if dry_run:
        if plan.pdf_url:
            return {
                "path": path,
                "title": title,
                "slug": slug,
                "pdf_url": plan.pdf_url,
                "destination": rel_dest,
                "status": "planned_idsa",
            }
        dois = entry.get("dois") or []
        return {
            "path": path,
            "title": title,
            "slug": slug,
            "destination": rel_dest,
            "dois": dois[:3],
            "status": "planned_doi" if dois else "skipped_no_source",
        }

    if plan.pdf_url:
        body, reason = try_download_pdf(session, plan.pdf_url)
        if body is not None:
            return save_plan_pdf(plan, body, source="idsa")
        return {
            "path": path,
            "title": title,
            "slug": slug,
            "pdf_url": plan.pdf_url,
            "destination": rel_dest,
            "status": "failed",
            "notes": reason,
        }

    page_entry = fetch_page_entry(session, path)
    dois = page_entry.get("dois") or []
    for doi in dois:
        oa_url = try_unpaywall_pdf_url(session, doi)
        if not oa_url:
            continue
        body, reason = try_download_any_pdf(session, oa_url)
        if body is not None:
            plan = DownloadPlan(
                path=path,
                title=title,
                slug=slug,
                pdf_url=oa_url,
                destination=destination,
            )
            result = save_plan_pdf(plan, body, source="unpaywall")
            result["doi"] = doi
            return result

    if dois:
        return {
            "path": path,
            "title": title,
            "slug": slug,
            "destination": rel_dest,
            "status": "needs_manual",
            "dois": dois[:3],
            "notes": "No open-access PDF found; download journal PDF manually.",
        }
    return {
        "path": path,
        "title": title,
        "slug": slug,
        "destination": rel_dest,
        "status": "skipped_no_source",
        "notes": "No IDSA PDF or journal DOI on guideline page.",
    }


def run_sequential(
    entries: list[dict[str, Any]],
    *,
    dry_run: bool,
    from_letter: str = "a",
) -> list[dict[str, Any]]:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    letter = from_letter.lower()[:1] or "a"
    ordered = sorted(entries, key=lambda e: e.get("title", "").lower())
    if letter != "a":
        ordered = [e for e in ordered if e.get("title", "").lower() >= letter]

    results: list[dict[str, Any]] = []
    for index, entry in enumerate(ordered, start=1):
        title = entry.get("title", entry["path"])
        print(f"[{index}/{len(ordered)}] {title[:90]}", flush=True)
        result = download_one_sequential(session, entry, dry_run=dry_run)
        results.append(result)
        print(f"  -> {result['status']}", flush=True)
        if not dry_run:
            time.sleep(RATE_LIMIT_S)
    return results


def fetch_page_entry(session: requests.Session, page: str) -> dict[str, Any]:
    path = page if page.startswith("/") else urlparse(page).path
    if not path.endswith("/"):
        path += "/"
    url = urljoin(BASE, path)
    response = session.get(url, timeout=TIMEOUT)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    title = soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else path
    pdfs: list[str] = []
    dois: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if ".pdf" in href.lower():
            pdfs.append(urljoin(BASE, href) if href.startswith("/") else href)
        if "doi.org" in href:
            dois.add(href)
    idsa_pdfs = sorted({clean_pdf_url(p) for p in pdfs if is_idsa_hosted(p)})
    return {
        "path": path,
        "title": title,
        "idsa_pdfs": idsa_pdfs,
        "doi_count": len(dois),
        "dois": sorted(dois)[:5],
    }


def plan_single(
    *,
    page: str | None,
    pdf_url: str | None,
    slug: str | None,
) -> DownloadPlan:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    if pdf_url:
        clean = clean_pdf_url(pdf_url)
        if not is_idsa_hosted(clean):
            raise ValueError("Only idsociety.org-hosted PDF URLs are supported.")
        document_slug = slug or slug_from_path(unquote(urlparse(clean).path))
        return DownloadPlan(
            path=clean,
            title=document_slug,
            slug=document_slug,
            pdf_url=clean,
            destination=GUIDELINES_ROOT / document_slug / "source.pdf",
        )

    if not page:
        raise ValueError("Provide --page or --pdf-url for single download.")

    entry = fetch_page_entry(session, page)
    primary = choose_primary_pdf(entry["path"], entry.get("idsa_pdfs") or [])
    if primary is None:
        doi_note = ""
        if entry.get("dois"):
            doi_note = f" Journal links: {', '.join(entry['dois'][:3])}"
        raise ValueError(
            f"No IDSA-hosted primary PDF for {entry['path']}.{doi_note} "
            "Download the journal PDF manually, then place it at "
            f"Guidelines/infectious/idsa/{slug_from_path(entry['path'])}/source.pdf"
        )
    document_slug = slug or slug_from_path(entry["path"])
    return DownloadPlan(
        path=entry["path"],
        title=entry["title"],
        slug=document_slug,
        pdf_url=primary,
        destination=GUIDELINES_ROOT / document_slug / "source.pdf",
    )


def execute(plans: list[DownloadPlan], *, dry_run: bool) -> list[dict[str, Any]]:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    results: list[dict[str, Any]] = []

    for plan in plans:
        if dry_run:
            results.append(
                {
                    "path": plan.path,
                    "title": plan.title,
                    "slug": plan.slug,
                    "pdf_url": plan.pdf_url,
                    "destination": str(plan.destination.relative_to(PROJECT_ROOT)),
                    "status": "planned",
                }
            )
            continue

        body, reason = try_download_pdf(session, plan.pdf_url)
        if body is None:
            results.append(
                {
                    "path": plan.path,
                    "title": plan.title,
                    "slug": plan.slug,
                    "pdf_url": plan.pdf_url,
                    "destination": str(plan.destination.relative_to(PROJECT_ROOT)),
                    "status": "failed",
                    "notes": reason,
                }
            )
            time.sleep(RATE_LIMIT_S)
            continue

        plan.destination.parent.mkdir(parents=True, exist_ok=True)
        plan.destination.write_bytes(body)
        results.append(
            {
                "path": plan.path,
                "title": plan.title,
                "slug": plan.slug,
                "pdf_url": plan.pdf_url,
                "destination": str(plan.destination.relative_to(PROJECT_ROOT)),
                "sha256": sha256_bytes(body),
                "bytes": len(body),
                "status": "downloaded",
                "migration_timestamp": utc_now_iso(),
            }
        )
        time.sleep(RATE_LIMIT_S)
    return results


def print_manual_intake_hint(destination: Path) -> None:
    rel = destination.relative_to(PROJECT_ROOT)
    print(f"After saving the PDF: python scripts/ingest_guideline.py {rel}")


def print_page_lookup(entry: dict[str, Any], *, slug: str | None = None) -> None:
    document_slug = slug or slug_from_path(entry["path"])
    destination = GUIDELINES_ROOT / document_slug / "source.pdf"
    print(f"Title: {entry['title']}")
    print(f"Slug:  {document_slug}")
    print(f"Path:  {destination.relative_to(PROJECT_ROOT)}")
    if entry.get("dois"):
        print("Journal DOI(s) — download one at a time with your access:")
        for doi in entry["dois"]:
            print(f"  {doi}")
    if entry.get("idsa_pdfs"):
        print("IDSA-hosted PDF(s) on this page:")
        for pdf in entry["idsa_pdfs"]:
            print(f"  {pdf}")
    print_manual_intake_hint(destination)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download IDSA-hosted guideline PDFs")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--refresh-catalog", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--page",
        metavar="URL_OR_PATH",
        help="Single guideline page — lookup DOI/slug, or download if IDSA-hosted",
    )
    parser.add_argument("--pdf-url", metavar="URL", help="Direct idsociety.org PDF URL (single download)")
    parser.add_argument("--slug", metavar="SLUG", help="Override document slug for --page / --pdf-url")
    parser.add_argument(
        "--lookup-only",
        action="store_true",
        help="With --page: print destination + DOI links only; do not download",
    )
    parser.add_argument(
        "--all-sequential",
        action="store_true",
        help="Process full catalog A→Z, one guideline at a time",
    )
    parser.add_argument(
        "--from-letter",
        default="a",
        metavar="A",
        help="With --all-sequential: start at titles beginning with this letter (default: a)",
    )
    args = parser.parse_args(argv)

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    if args.all_sequential:
        if args.refresh_catalog or not CATALOG_PATH.exists():
            entries = crawl_catalog(session)
        else:
            entries = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))["entries"]
        results = run_sequential(
            entries,
            dry_run=not args.execute,
            from_letter=args.from_letter,
        )
        summary: dict[str, int] = {}
        for result in results:
            summary[result["status"]] = summary.get(result["status"], 0) + 1
        report = {
            "generated_at": utc_now_iso(),
            "dry_run": not args.execute,
            "from_letter": args.from_letter.lower()[:1] or "a",
            "summary": summary,
            "entries": results,
        }
        if args.execute:
            SEQUENTIAL_MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
            SEQUENTIAL_MANIFEST_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(summary)
        return 1 if summary.get("failed", 0) else 0

    if args.page or args.pdf_url:
        if args.lookup_only and args.pdf_url:
            parser.error("--lookup-only requires --page")
        if args.lookup_only:
            entry = fetch_page_entry(session, args.page)
            print_page_lookup(entry, slug=args.slug)
            return 0
        try:
            plan = plan_single(page=args.page, pdf_url=args.pdf_url, slug=args.slug)
        except ValueError as exc:
            print(exc)
            return 1
        downloaded = execute([plan], dry_run=not args.execute)
        if args.json:
            print(json.dumps(downloaded[0], indent=2))
        else:
            entry = downloaded[0]
            print(f"{entry['status'].upper():10} {entry['destination']}")
            if entry["status"] == "downloaded":
                print_manual_intake_hint(plan.destination)
        return 1 if downloaded[0]["status"] == "failed" else 0

    if args.refresh_catalog or not CATALOG_PATH.exists():
        entries = crawl_catalog(session)
    else:
        entries = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))["entries"]

    plans, skipped = build_plans(entries)
    downloaded = execute(plans, dry_run=not args.execute)

    report = {
        "generated_at": utc_now_iso(),
        "dry_run": not args.execute,
        "summary": {
            "catalog_pages": len(entries),
            "planned": sum(1 for r in downloaded if r["status"] == "planned"),
            "downloaded": sum(1 for r in downloaded if r["status"] == "downloaded"),
            "failed": sum(1 for r in downloaded if r["status"] == "failed"),
            "skipped": len(skipped),
        },
        "entries": downloaded + skipped,
    }

    if args.execute:
        MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(report["summary"])
        for entry in downloaded:
            if entry["status"] in {"planned", "downloaded"}:
                print(f"{entry['status'].upper():10} {entry['destination']}")
            else:
                print(f"FAILED     {entry['destination']} ({entry.get('notes')})")
        for entry in skipped[:10]:
            print(f"SKIPPED    {entry.get('status')} {entry.get('path')}")
        if len(skipped) > 10:
            print(f"... {len(skipped) - 10} more skipped")

    return 1 if report["summary"]["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
