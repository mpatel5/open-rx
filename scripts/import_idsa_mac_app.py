#!/usr/bin/env python3
"""Import IDSA guideline PDFs from the Mac/iOS IDSA Guidelines app cache.

Reads guideline metadata from:
  ~/Library/Containers/org.idsociety.guidelines/Data/Documents/guidelineDb.db

Downloads any idsociety.org pdf_download_url values not already present under
Guidelines/infectious/idsa/<slug>/source.pdf.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests

from backend.paths import PROJECT_ROOT

APP_DB = (
    Path.home()
    / "Library/Containers/org.idsociety.guidelines/Data/Documents/guidelineDb.db"
)
GUIDELINES_ROOT = PROJECT_ROOT / "Guidelines" / "infectious" / "idsa"
MANIFEST_PATH = PROJECT_ROOT / "data" / "mappings" / "idsa_mac_app_import_manifest.json"
USER_AGENT = "OpenRx-EvidenceAcquisition/1.0 (+authorized-direct-pdf; idsociety.org only)"
TIMEOUT = 45
RATE_LIMIT_S = 0.4

GUIDELINE_BLOCK_RE = re.compile(
    r'"guideline_title"\s*:\s*"([^"]+)".*?'
    r'"guideline_url"\s*:\s*"([^"]+)".*?'
    r'"pdf_download_url"\s*:\s*"([^"]*)"',
    re.S,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slug_from_path(path: str) -> str:
    slug = path.strip("/").split("/")[-1]
    slug = re.sub(r"[^a-z0-9]+", "_", slug.lower()).strip("_")
    return slug[:90]


def parse_app_guidelines(raw: str) -> list[dict[str, str | None]]:
    seen: set[str] = set()
    entries: list[dict[str, str | None]] = []
    for match in GUIDELINE_BLOCK_RE.finditer(raw):
        title, url, pdf = match.group(1), match.group(2), match.group(3)
        if url in seen:
            continue
        seen.add(url)
        entries.append(
            {
                "title": title,
                "url": url,
                "pdf_url": pdf if pdf not in ("", "null", "None") else None,
            }
        )
    return sorted(entries, key=lambda e: e["title"].lower())  # type: ignore[index]


def try_download_pdf(session: requests.Session, url: str) -> tuple[bytes | None, str | None]:
    clean = url.split("#")[0].split("?")[0]
    response = session.get(clean, timeout=TIMEOUT)
    if response.status_code != 200:
        return None, f"HTTP {response.status_code}"
    content_type = response.headers.get("content-type", "").lower()
    body = response.content
    if "application/pdf" in content_type or body.startswith(b"%PDF"):
        return body, None
    return None, f"Not a PDF ({content_type or 'unknown'})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import PDFs from IDSA Mac app cache")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--app-db",
        type=Path,
        default=APP_DB,
        help="Path to org.idsociety.guidelines guidelineDb.db",
    )
    args = parser.parse_args(argv)

    if not args.app_db.exists():
        raise SystemExit(f"IDSA app database not found: {args.app_db}")

    entries = parse_app_guidelines(args.app_db.read_text(encoding="utf-8", errors="replace"))
    with_pdf = [e for e in entries if e["pdf_url"]]
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    results: list[dict[str, object]] = []
    for entry in with_pdf:
        path = urlparse(entry["url"]).path
        slug = slug_from_path(path)
        destination = GUIDELINES_ROOT / slug / "source.pdf"
        rel_dest = str(destination.relative_to(PROJECT_ROOT))
        pdf_url = entry["pdf_url"]
        assert pdf_url

        if destination.exists():
            results.append(
                {
                    "title": entry["title"],
                    "url": entry["url"],
                    "pdf_url": pdf_url,
                    "destination": rel_dest,
                    "status": "skipped_already_present",
                }
            )
            continue

        if not args.execute:
            results.append(
                {
                    "title": entry["title"],
                    "url": entry["url"],
                    "pdf_url": pdf_url,
                    "destination": rel_dest,
                    "status": "planned",
                }
            )
            continue

        body, reason = try_download_pdf(session, pdf_url)
        if body is None:
            results.append(
                {
                    "title": entry["title"],
                    "url": entry["url"],
                    "pdf_url": pdf_url,
                    "destination": rel_dest,
                    "status": "failed",
                    "notes": reason,
                }
            )
            time.sleep(RATE_LIMIT_S)
            continue

        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(body)
        results.append(
            {
                "title": entry["title"],
                "url": entry["url"],
                "pdf_url": pdf_url,
                "destination": rel_dest,
                "status": "downloaded",
                "sha256": sha256_bytes(body),
                "bytes": len(body),
                "migration_timestamp": utc_now_iso(),
            }
        )
        time.sleep(RATE_LIMIT_S)

    summary: dict[str, int] = {}
    for result in results:
        status = str(result["status"])
        summary[status] = summary.get(status, 0) + 1

    report = {
        "generated_at": utc_now_iso(),
        "dry_run": not args.execute,
        "app_db": str(args.app_db),
        "catalog_guidelines": len(entries),
        "with_pdf_url": len(with_pdf),
        "summary": summary,
        "entries": results,
    }

    if args.execute:
        MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(report["summary"])
        for result in results:
            if result["status"] in {"planned", "downloaded"}:
                print(f"{str(result['status']).upper():10} {result['destination']}")
            elif result["status"] == "failed":
                print(f"FAILED     {result['destination']} ({result.get('notes')})")

    return 1 if summary.get("failed", 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
