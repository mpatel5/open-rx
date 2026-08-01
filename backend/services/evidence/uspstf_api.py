"""USPSTF Prevention TaskForce API — Tier 1 official API client.

Licensed use requires:
- Reproduce recommendation text verbatim (HTML fields are authoritative).
- Cite USPSTF / AHRQ appropriately.
- Cache locally; refresh only after timestamp / ETag check (moderate API use).

API docs: https://data.uspreventiveservicestaskforce.org/README.md
Copyright: https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics/copyright-notice
"""

from __future__ import annotations

import json
import os
import re
import html as html_module
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT

USPSTF_API_BASE = "https://data.uspreventiveservicestaskforce.org/api/json"
USPSTF_COPYRIGHT_URL = (
    "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics/copyright-notice"
)
USPSTF_INSTRUCTIONS_URL = (
    "https://www.uspreventiveservicestaskforce.org/files/preventiontaskforce_data_api_wi_wlink.pdf"
)
DEFAULT_CACHE_DIR = (
    PROJECT_ROOT / "data" / "evidence" / "preventive" / "uspstf" / "prevention_taskforce_api"
)
PAYLOAD_FILENAME = "recommendations.json"
META_FILENAME = "meta.json"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def api_key_from_env(*, env_var: str = "OPENRX_USPSTF_API_KEY") -> str:
    key = os.environ.get(env_var, "").strip()
    if not key:
        raise ValueError(
            f"{env_var} is not set. Request a Prevention TaskForce API key from "
            "uspstfpda@ahrq.gov and add it to .env (never commit the key)."
        )
    return key


def build_api_url(api_key: str) -> str:
    return f"{USPSTF_API_BASE}?{urllib.parse.urlencode({'key': api_key})}"


def cache_paths(cache_dir: Path | None = None) -> tuple[Path, Path]:
    root = cache_dir or DEFAULT_CACHE_DIR
    return root / PAYLOAD_FILENAME, root / META_FILENAME


def load_cache_meta(cache_dir: Path | None = None) -> dict[str, Any]:
    _, meta_path = cache_paths(cache_dir)
    if not meta_path.exists():
        return {}
    return json.loads(meta_path.read_text(encoding="utf-8"))


def load_cached_payload(cache_dir: Path | None = None) -> dict[str, Any] | None:
    payload_path, _ = cache_paths(cache_dir)
    if not payload_path.exists():
        return None
    return json.loads(payload_path.read_text(encoding="utf-8"))


def _risk_code_index(payload: dict[str, Any]) -> dict[str, str]:
    """Map risk code (PREGNANT, TOBACCO, …) → risk id string."""
    index: dict[str, str] = {}
    for risk_id, entry in (payload.get("risks") or {}).items():
        if not isinstance(entry, dict):
            continue
        code = str(entry.get("code") or "").strip().upper()
        if code:
            index[code] = str(risk_id)
    return index


def filter_recommendations(
    payload: dict[str, Any],
    *,
    age: int = -1,
    sex: str | None = None,
    pregnant: bool = False,
    tobacco: bool = False,
    sexually_active: bool = False,
    grades: list[str] | None = None,
    bmi: str | None = None,
) -> list[dict[str, Any]]:
    """Client-side filter per USPSTF API README (local filtering recommended)."""
    grade_filter = {g.strip().upper() for g in (grades or []) if g}
    sex_norm = (sex or "").strip().lower() or None
    risk_codes = _risk_code_index(payload)
    pregnant_id = risk_codes.get("PREGNANT")
    tobacco_id = risk_codes.get("TOBACCO")
    sexually_active_id = risk_codes.get("SEXUALLYACTIVE")

    matched: list[dict[str, Any]] = []
    for rec in payload.get("specificRecommendations") or []:
        if not isinstance(rec, dict):
            continue
        age_range = rec.get("ageRange") or [0, 99]
        try:
            age_min, age_max = int(age_range[0]), int(age_range[1])
        except (TypeError, ValueError, IndexError):
            age_min, age_max = 0, 99

        rec_sex = str(rec.get("sex") or "men and women").strip().lower()
        if age >= 0 and not (age_min <= age <= age_max):
            continue
        if rec_sex != "men and women" and sex_norm and rec_sex != sex_norm:
            continue

        risk_ids = {str(item) for item in (rec.get("risk") or [])}
        has_pregnant = bool(pregnant_id and pregnant_id in risk_ids)
        has_tobacco = bool(tobacco_id and tobacco_id in risk_ids)
        has_sexually_active = bool(sexually_active_id and sexually_active_id in risk_ids)
        risk_ok = (
            (has_pregnant and pregnant)
            or (has_tobacco and tobacco)
            or (has_sexually_active and sexually_active)
            or (not has_sexually_active and not has_tobacco and not has_pregnant)
        )
        if not risk_ok:
            continue

        grade = str(rec.get("grade") or "").strip().upper()
        if grade_filter and grade not in grade_filter:
            continue

        rec_bmi = str(rec.get("bmi") or "").strip().upper()
        if bmi:
            bmi_norm = bmi.strip().upper()
            bmi_ok = rec_bmi == bmi_norm
            if not bmi_ok and bmi_norm in {"O", "OB"} and rec_bmi == "N":
                bmi_ok = True
            if not bmi_ok and bmi_norm == "OB" and rec_bmi == "O":
                bmi_ok = True
            if not bmi_ok:
                continue

        matched.append(rec)
    return matched


@dataclass(frozen=True)
class SyncResult:
    status: str  # acquired | not_modified | dry_run
    recommendation_count: int
    cache_dir: Path
    synced_at: str | None = None


def _fetch_json(
    url: str,
    *,
    etag: str | None = None,
    last_modified: str | None = None,
    timeout: float = 120.0,
) -> tuple[int, dict[str, str], dict[str, Any] | None]:
    headers: dict[str, str] = {"Accept": "application/json"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            body = response.read().decode(charset)
            payload = json.loads(body) if body.strip() else {}
            response_headers = {k: v for k, v in response.headers.items()}
            return response.status, response_headers, payload
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return 304, {k: v for k, v in exc.headers.items()}, None
        raise


def sync_recommendations(
    *,
    api_key: str | None = None,
    cache_dir: Path | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> SyncResult:
    """Download (or refresh) the full USPSTF JSON cache."""
    key = api_key or api_key_from_env()
    root = cache_dir or DEFAULT_CACHE_DIR
    payload_path, meta_path = cache_paths(root)
    prior_meta = load_cache_meta(root)

    if force:
        etag = None
        last_modified = None
    else:
        etag = prior_meta.get("etag")
        last_modified = prior_meta.get("last_modified")

    url = build_api_url(key)
    status, response_headers, payload = _fetch_json(
        url,
        etag=None if force else etag,
        last_modified=None if force else last_modified,
    )

    if status == 304:
        count = int(prior_meta.get("recommendation_count") or 0)
        return SyncResult(
            status="not_modified",
            recommendation_count=count,
            cache_dir=root,
            synced_at=prior_meta.get("synced_at"),
        )

    if payload is None:
        raise ValueError("USPSTF API returned an empty payload")

    recommendations = payload.get("specificRecommendations") or []
    count = len(recommendations) if isinstance(recommendations, list) else 0
    synced_at = utc_now_iso()
    meta = {
        "organization": "U.S. Preventive Services Task Force",
        "organization_id": "uspstf",
        "domain": "preventive",
        "rag_partition": "preventive/uspstf",
        "acquisition": {
            "tier": 1,
            "method": "official_api",
            "source_url": USPSTF_API_BASE,
            "license_status": "authorized_api",
            "license_notes": (
                "Authorized Prevention TaskForce API. Present USPSTF text verbatim with "
                "appropriate citation. See copyright notice URL."
            ),
            "copyright_notice_url": USPSTF_COPYRIGHT_URL,
            "instructions_url": USPSTF_INSTRUCTIONS_URL,
            "audience": "United States",
        },
        "synced_at": synced_at,
        "recommendation_count": count,
        "etag": response_headers.get("ETag"),
        "last_modified": response_headers.get("Last-Modified"),
        "http_status": status,
    }

    if dry_run:
        return SyncResult(
            status="dry_run",
            recommendation_count=count,
            cache_dir=root,
            synced_at=synced_at,
        )

    root.mkdir(parents=True, exist_ok=True)
    payload_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return SyncResult(
        status="acquired",
        recommendation_count=count,
        cache_dir=root,
        synced_at=synced_at,
    )


def _strip_html(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", text).strip()


def patient_filter_context(patient: dict | None) -> dict[str, Any]:
    """Map OpenRx patient dict → USPSTF filter parameters."""
    patient = patient or {}
    age_raw = patient.get("age")
    age = int(age_raw) if age_raw is not None else -1

    sex_raw = str(patient.get("sex") or "").strip().lower()
    if sex_raw in {"m", "male"}:
        sex = "male"
    elif sex_raw in {"f", "female"}:
        sex = "female"
    else:
        sex = None

    conditions = " ".join(str(item).lower() for item in (patient.get("conditions") or []))
    social = patient.get("social_history") or {}
    tobacco = bool(
        patient.get("tobacco")
        or patient.get("tobacco_use")
        or social.get("tobacco")
        or social.get("smoking")
        or "tobacco" in conditions
        or "smok" in conditions
    )
    pregnant = bool(patient.get("pregnant"))
    if sex != "female":
        pregnant = False

    return {
        "age": age,
        "sex": sex,
        "pregnant": pregnant,
        "tobacco": tobacco,
        "sexually_active": bool(patient.get("sexually_active")),
        "grades": ["A", "B", "C", "D", "I"],
    }


def recommendation_url(payload: dict[str, Any], recommendation: dict[str, Any]) -> str | None:
    general_id = recommendation.get("general")
    general = (payload.get("generalRecommendations") or {}).get(str(general_id)) or {}
    alias = general.get("uspstfAlias")
    if not alias:
        return None
    return f"https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/{alias}"


_CONSUMER_TOOL_PATTERNS: list[tuple[int, re.Pattern[str]]] = [
    (10, re.compile(r"consumer guide", re.I)),
    (20, re.compile(r"what you should know", re.I)),
    (30, re.compile(r"what is\b", re.I)),
    (40, re.compile(r"information for patients", re.I)),
    (50, re.compile(r"jama patient page", re.I)),
    (60, re.compile(r"let's talk about it", re.I)),
]
_CONSUMER_TOOL_EXCLUDE = re.compile(
    r"information for professionals|putting prevention into practice|podcast|clinician|provider guide",
    re.I,
)


def select_consumer_tool(
    tool_ids: list[Any] | None,
    tools: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Pick the best USPSTF Information for Consumers tool for a recommendation."""
    tools = tools or {}
    candidates: list[tuple[int, int, dict[str, Any]]] = []
    for tool_id in tool_ids or []:
        entry = tools.get(str(tool_id))
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title") or "").strip()
        if not title or _CONSUMER_TOOL_EXCLUDE.search(title):
            continue
        score = 999
        for pattern_score, pattern in _CONSUMER_TOOL_PATTERNS:
            if pattern.search(title):
                score = min(score, pattern_score)
        if score == 999:
            continue
        text_len = len(str(entry.get("text") or "").strip())
        candidates.append((score, -text_len, entry))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[0][2]


def _as_html_fragment(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "<" in text and ">" in text:
        return text
    return f"<p>{html_module.escape(text)}</p>"


def _first_paragraph_html(html: str) -> str:
    text = str(html or "").strip()
    if not text:
        return ""
    match = re.search(r"<p[^>]*>.*?</p>", text, flags=re.I | re.S)
    if match:
        return match.group(0).strip()
    return _as_html_fragment(_strip_html(text))


def _short_consumer_summary_html(
    *,
    tool_text: str = "",
    recommendation_text: str = "",
    pathway_to_benefit: str = "",
    service_frequency: str = "",
    max_plain_chars: int = 320,
) -> str:
    """Pick a short verbatim USPSTF excerpt suitable for patient reading."""
    tool_text = str(tool_text or "").strip()
    if tool_text:
        plain_len = len(_strip_html(tool_text))
        if plain_len <= max_plain_chars:
            return tool_text
        first_paragraph = _first_paragraph_html(tool_text)
        if first_paragraph and len(_strip_html(first_paragraph)) <= max_plain_chars:
            return first_paragraph

    recommendation_text = str(recommendation_text or "").strip()
    if recommendation_text:
        plain_len = len(_strip_html(recommendation_text))
        if plain_len <= max_plain_chars:
            return recommendation_text if "<" in recommendation_text else _as_html_fragment(_strip_html(recommendation_text))
        first_paragraph = _first_paragraph_html(recommendation_text)
        if first_paragraph:
            return first_paragraph

    pathway = str(pathway_to_benefit or "").strip()
    if pathway:
        plain_pathway = _strip_html(pathway)
        if plain_pathway and len(plain_pathway) <= max_plain_chars:
            return _as_html_fragment(plain_pathway) if "<" not in pathway else _first_paragraph_html(pathway) or _as_html_fragment(plain_pathway)

    service_frequency = str(service_frequency or "").strip()
    if service_frequency:
        first_paragraph = _first_paragraph_html(service_frequency)
        if first_paragraph and len(_strip_html(first_paragraph)) <= max_plain_chars:
            return first_paragraph

    return ""


def _consumer_topic_title(general: dict[str, Any], recommendation: dict[str, Any]) -> str:
    for candidate in (
        general.get("topic"),
        general.get("title"),
        _strip_html(str(recommendation.get("title") or "")),
    ):
        text = str(candidate or "").strip()
        if text:
            return text.split(" -- ", 1)[0].strip()
    return ""


def consumer_fields_for_recommendation(
    payload: dict[str, Any],
    recommendation: dict[str, Any],
    general: dict[str, Any],
    *,
    grade_statement: str = "",
) -> dict[str, Any]:
    """Build patient-facing USPSTF fields from Information for Consumers materials."""
    tool = select_consumer_tool(general.get("tool"), payload.get("tools") or {})
    topic_url = recommendation_url(payload, recommendation)
    tool_text = str(tool.get("text") or "").strip() if tool else ""
    recommendation_text = str(recommendation.get("text") or "").strip()
    title = _consumer_topic_title(general, recommendation)
    summary_html = _short_consumer_summary_html(
        tool_text=tool_text,
        recommendation_text=recommendation_text,
        pathway_to_benefit=str(general.get("pathwayToBenefit") or ""),
        service_frequency=str(recommendation.get("servFreq") or ""),
    )
    material_title = str(tool.get("title") or "").strip() if tool else ""
    if tool:
        url = str(tool.get("url") or topic_url or "").strip() or None
        detail_html = tool_text if tool_text and tool_text != summary_html else ""
        return {
            "title_html": _as_html_fragment(title),
            "summary_html": summary_html,
            "text_html": detail_html,
            "url": url,
            "material_title": material_title or None,
            "material_type": "consumer_tool",
        }

    return {
        "title_html": _as_html_fragment(title),
        "summary_html": summary_html,
        "text_html": "",
        "url": topic_url,
        "material_title": None,
        "material_type": "topic_link",
    }


def recommendations_for_patient(
    patient: dict | None,
    *,
    cache_dir: Path | None = None,
    grades: list[str] | None = None,
) -> dict[str, Any] | None:
    """Return USPSTF recommendations for a patient from the local API cache."""
    payload = load_cached_payload(cache_dir)
    if not payload:
        return None

    context = patient_filter_context(patient)
    if grades is not None:
        context["grades"] = grades

    matched = filter_recommendations(payload, **context)
    items: list[dict[str, Any]] = []
    for rec in matched:
        general_id = rec.get("general")
        general = (payload.get("generalRecommendations") or {}).get(str(general_id)) or {}
        grade = str(rec.get("grade") or "")
        grade_ver = int(rec.get("gradeVer") or 0)
        grade_texts = (payload.get("grades") or {}).get(grade) or []
        grade_statement = (
            grade_texts[grade_ver]
            if grade_ver < len(grade_texts)
            else (grade_texts[-1] if grade_texts else "")
        )
        items.append(
            {
                "id": rec.get("id"),
                "title_html": rec.get("title") or "",
                "title": _strip_html(str(rec.get("title") or "")),
                "grade": grade,
                "text_html": rec.get("text") or "",
                "text": _strip_html(str(rec.get("text") or "")),
                "grade_statement_html": grade_statement,
                "grade_statement": _strip_html(str(grade_statement)),
                "topic": general.get("topic") or general.get("title"),
                "topic_year": general.get("topicYear"),
                "url": recommendation_url(payload, rec),
                "consumer": consumer_fields_for_recommendation(
                    payload,
                    rec,
                    general,
                    grade_statement=grade_statement,
                ),
            }
        )

    return {
        "organization": "U.S. Preventive Services Task Force",
        "source": "USPSTF Prevention TaskForce API",
        "copyright_notice_url": USPSTF_COPYRIGHT_URL,
        "citation": (
            "U.S. Preventive Services Task Force. Recommendation text reproduced verbatim "
            "from the authorized Prevention TaskForce API."
        ),
        "audience": "United States",
        "recommendation_count": len(items),
        "items": items,
    }
