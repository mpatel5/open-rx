"""Shared helpers for reference-catalog sync scripts."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
from backend.paths import CATALOGS_DIR, GENERATED_DATA_DIR, REFERENCE_DATA_DIR, SYNC_DIR

DATA_DIR = REFERENCE_DATA_DIR
OPS_DIR = GENERATED_DATA_DIR


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def write_json(path: Path, payload: dict, *, dry_run: bool = False) -> None:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if dry_run:
        print(f"[dry-run] would write {path} ({len(text)} bytes)")
        return
    path.write_text(text)


def bump_catalog_version(payload: dict) -> int:
    version = int(payload.get("catalog_version") or 0) + 1
    payload["catalog_version"] = version
    payload["synced_at"] = utc_now_iso()
    return version


def fetch_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
) -> Any:
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return json.loads(response.read().decode(charset))


def fetch_text(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
) -> str:
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def head_metadata(url: str, *, timeout: float = 30.0) -> dict[str, str | None]:
    request = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return {
            "last_modified": response.headers.get("Last-Modified"),
            "etag": response.headers.get("ETag"),
            "status": str(response.status),
        }


def paginate_postgrest(
    base_url: str,
    *,
    page_size: int = 1000,
    timeout: float = 60.0,
) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        separator = "&" if "?" in base_url else "?"
        url = f"{base_url}{separator}limit={page_size}&offset={offset}"
        batch = fetch_json(url, timeout=timeout)
        if not isinstance(batch, list):
            raise ValueError(f"Expected JSON array from {url}, got {type(batch).__name__}")
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return rows


def rule_diff(before: dict[str, dict], after: dict[str, dict]) -> dict[str, list[str]]:
    before_ids = set(before)
    after_ids = set(after)
    changed = [
        rule_id
        for rule_id in sorted(before_ids & after_ids)
        if before[rule_id] != after[rule_id]
    ]
    return {
        "added": sorted(after_ids - before_ids),
        "removed": sorted(before_ids - after_ids),
        "changed": changed,
    }


def maybe_reseed(*, dry_run: bool = False) -> None:
    if dry_run or os.environ.get("OPENRX_SYNC_SKIP_RESEED") == "1":
        return
    sys.path.insert(0, str(ROOT))
    from backend.reference_db import seed_reference_db

    result = seed_reference_db(force=True)
    print(f"Reseeded reference_db: {result.get('seeded_catalogs')}")


def post_webhook(message: str, payload: dict) -> None:
    url = os.environ.get("OPENRX_GUIDELINE_WATCH_WEBHOOK")
    if not url:
        return
    body = json.dumps({"message": message, **payload}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20.0):
            pass
    except urllib.error.URLError as exc:
        print(f"Webhook delivery failed: {exc}", file=sys.stderr)
