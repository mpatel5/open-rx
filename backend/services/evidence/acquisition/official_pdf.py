"""Tier 4 — Official PDF acquisition from a curated allowlist of direct URLs.

Only downloads when the response is clearly an application/pdf (or PDF magic
bytes). On 403, paywall, or HTML portal responses: skip, log, and do **not**
scrape or retry with bypass techniques.

CLI::

    python -m backend.services.evidence.acquisition.official_pdf
    python -m backend.services.evidence.acquisition.official_pdf --dry-run
    python -m backend.services.evidence.acquisition.official_pdf --id uspstf_breast_cancer_bulletin_2024
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend.paths import PROJECT_ROOT
from backend.services.evidence.acquisition.document_store import (
    append_acquisition_log,
    build_meta,
    package_dir,
    write_evidence_package,
)
from backend.services.evidence.acquisition.types import AcquisitionMethod

DEFAULT_CATALOG = (
    PROJECT_ROOT
    / "data"
    / "reference"
    / "evidence_acquisition"
    / "tier4_official_pdfs.json"
)

USER_AGENT = "OpenRx-EvidenceAcquisition/1.0 (+authorized-direct-pdf; no-scrape)"
MAX_BYTES = 25 * 1024 * 1024  # safety cap for a single official PDF


@dataclass
class DownloadOutcome:
    target_id: str
    status: str  # acquired | skipped | exists
    path: Path | None = None
    reason: str | None = None
    source_url: str | None = None


def load_catalog(path: Path | None = None) -> dict[str, Any]:
    catalog_path = path or DEFAULT_CATALOG
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "targets" not in data:
        raise ValueError(f"Invalid Tier 4 catalog: {catalog_path}")
    return data


def list_targets(
    *,
    catalog_path: Path | None = None,
    target_id: str | None = None,
) -> list[dict[str, Any]]:
    targets = list(load_catalog(catalog_path)["targets"])
    if target_id:
        targets = [t for t in targets if t.get("id") == target_id]
    return targets


def _urls_for(target: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    primary = target.get("source_url")
    if primary:
        urls.append(str(primary))
    for alt in target.get("alt_urls") or []:
        if alt and str(alt) not in urls:
            urls.append(str(alt))
    return urls


def _is_pdf_bytes(data: bytes, content_type: str | None) -> bool:
    if data[:4] == b"%PDF":
        return True
    ctype = (content_type or "").lower()
    return "application/pdf" in ctype and data[:4] == b"%PDF"


def fetch_pdf(url: str, *, timeout: float = 60.0) -> tuple[bytes, str | None, int]:
    """GET a direct URL. Returns (body, content_type, http_status).

    Raises PermissionError-like skip via return of non-PDF / HTTPError handled
    by caller. Does not follow into HTML scrapers.
    """
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*"})
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 — curated allowlist only
        status = getattr(resp, "status", None) or resp.getcode()
        content_type = resp.headers.get("Content-Type")
        body = resp.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError(f"Response exceeds {MAX_BYTES} byte safety cap")
    return body, content_type, int(status)


def try_download_pdf(urls: list[str]) -> tuple[bytes | None, str | None, str]:
    """Try each URL once. Returns (bytes|None, used_url|None, reason)."""
    last_reason = "no_urls"
    for url in urls:
        try:
            body, content_type, status = fetch_pdf(url)
        except HTTPError as exc:
            last_reason = f"HTTP {exc.code} for {url}"
            if exc.code in {401, 403, 404, 451}:
                # Do not retry with alternate techniques — record and continue alts only
                continue
            continue
        except URLError as exc:
            last_reason = f"URL error for {url}: {exc.reason}"
            continue
        except Exception as exc:  # noqa: BLE001
            last_reason = f"Fetch error for {url}: {exc}"
            continue

        if status >= 400:
            last_reason = f"HTTP {status} for {url}"
            continue
        # Reject HTML portals even with 200
        head = body[:200].lstrip().lower()
        if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
            last_reason = f"HTML portal response (not a direct PDF) for {url}"
            continue
        if not _is_pdf_bytes(body, content_type):
            last_reason = (
                f"Non-PDF content-type={content_type!r} for {url} "
                f"(magic={body[:8]!r})"
            )
            continue
        return body, url, "ok"
    return None, None, last_reason


def acquire_target(
    target: dict[str, Any],
    *,
    dry_run: bool = False,
    force: bool = False,
) -> DownloadOutcome:
    target_id = str(target["id"])
    rag_partition = str(target["rag_partition"])
    doc_id = str(target.get("doc_id") or target_id)
    version = target.get("version")
    version_s = str(version) if version is not None else None
    dest = package_dir(rag_partition, doc_id, version_s)
    urls = _urls_for(target)

    if dest.exists() and (dest / "meta.json").exists() and not force:
        return DownloadOutcome(
            target_id=target_id,
            status="exists",
            path=dest,
            reason="package already present (use --force to re-download)",
            source_url=urls[0] if urls else None,
        )

    if dry_run:
        return DownloadOutcome(
            target_id=target_id,
            status="skipped",
            reason=f"dry-run; would fetch {urls[0] if urls else '(no url)'}",
            source_url=urls[0] if urls else None,
        )

    if target.get("skip"):
        reason = str(target.get("skip_reason") or "marked skip in catalog")
        return DownloadOutcome(
            target_id=target_id,
            status="skipped",
            reason=reason,
            source_url=urls[0] if urls else None,
        )

    body, used_url, reason = try_download_pdf(urls)
    if body is None or used_url is None:
        return DownloadOutcome(
            target_id=target_id,
            status="skipped",
            reason=reason,
            source_url=urls[0] if urls else None,
        )

    meta = build_meta(
        organization=str(target["organization"]),
        organization_id=target.get("organization_id"),
        domain=str(target["domain"]),
        title=str(target["title"]),
        version=version_s,
        rag_partition=rag_partition,
        acquisition_tier=4,
        acquisition_method=AcquisitionMethod.PDF.value,
        license_status=str(target.get("license_status") or "public"),
        license_notes=target.get("license_notes"),
        source_url=used_url,
        source_filename=f"{doc_id}.pdf",
        extra={
            "connector_id": target.get("connector_id"),
            "catalog_id": target_id,
        },
    )

    with tempfile.TemporaryDirectory(prefix="openrx_tier4_") as tmp:
        tmp_pdf = Path(tmp) / f"{doc_id}.pdf"
        tmp_pdf.write_bytes(body)
        package = write_evidence_package(tmp_pdf, rag_partition, doc_id, meta)

    return DownloadOutcome(
        target_id=target_id,
        status="acquired",
        path=package,
        source_url=used_url,
    )


def acquire_all(
    *,
    catalog_path: Path | None = None,
    target_id: str | None = None,
    dry_run: bool = False,
    force: bool = False,
    write_log: bool = True,
) -> list[DownloadOutcome]:
    outcomes = [
        acquire_target(t, dry_run=dry_run, force=force)
        for t in list_targets(catalog_path=catalog_path, target_id=target_id)
    ]
    if write_log and not dry_run:
        lines: list[str] = ["### Tier 4 official PDF run"]
        for o in outcomes:
            if o.status == "acquired":
                rel = o.path
                try:
                    rel = o.path.relative_to(PROJECT_ROOT) if o.path else None
                except ValueError:
                    rel = o.path
                lines.append(
                    f"- **acquired** `{o.target_id}` ← `{o.source_url}` → `{rel}`"
                )
            elif o.status == "exists":
                rel = o.path
                try:
                    rel = o.path.relative_to(PROJECT_ROOT) if o.path else None
                except ValueError:
                    rel = o.path
                lines.append(f"- **exists** `{o.target_id}` at `{rel}` ({o.reason})")
            else:
                lines.append(
                    f"- **skipped** `{o.target_id}` — {o.reason}"
                    + (f" (url: `{o.source_url}`)" if o.source_url else "")
                )
        append_acquisition_log(lines)
    return outcomes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Download curated Tier 4 official PDFs (direct URLs only)"
    )
    parser.add_argument("--catalog", type=Path, default=None)
    parser.add_argument("--id", dest="target_id", default=None, help="Single catalog id")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true", help="Re-download even if present")
    parser.add_argument("--no-log", action="store_true", help="Do not append ACQUISITION_LOG.md")
    args = parser.parse_args(argv)

    outcomes = acquire_all(
        catalog_path=args.catalog,
        target_id=args.target_id,
        dry_run=args.dry_run,
        force=args.force,
        write_log=not args.no_log,
    )
    if not outcomes:
        print("No Tier 4 targets matched.", file=sys.stderr)
        return 1
    for o in outcomes:
        loc = f" → {o.path}" if o.path else ""
        detail = f" ({o.reason})" if o.reason else ""
        print(f"{o.status}: {o.target_id}{loc}{detail}")
    return 0 if any(o.status in {"acquired", "exists"} for o in outcomes) else 2


if __name__ == "__main__":
    raise SystemExit(main())
