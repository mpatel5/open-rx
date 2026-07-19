"""Shippable-source guard for clinician/patient-facing evidence citations.

OpenRx may *author* rules with academic/licensed references (ClinicalKey,
Lexicomp, etc.), but shipped UI citations must not present those aggregators
as the evidence source. Prefer public-domain / publicly linkable provenance
(FDA DailyMed, openFDA, CDC, USPSTF, NIH/LactMed, MotherToBaby, PubMed) and
named society guidelines with a public URL. Bare \"Clinical Guideline\" without
a named public body is not diligence-safe.
"""

from __future__ import annotations

from urllib.parse import urlparse
import re

# Licensed / academic aggregators — useful for authoring, not for shipped attribution.
_BLOCKED_DISPLAY_MARKERS = (
    "clinicalkey",
    "lexicomp",
    "uptodate",
    "micromedex",
    "elsevier",
    "drug class overview",
    "class overview",
    "pharmacist-curated",
    "pharmacist curated",
)

# Public-domain or freely linkable government / NIH sources.
_PUBLIC_MARKERS = (
    "fda",
    "dailymed",
    "openfda",
    "cdc",
    "uspstf",
    "nih",
    "nlm",
    "lactmed",
    "mothertobaby",
    "pubmed",
    "pmc",
    "clinicaltrials.gov",
)

# Named societies — may keep a guideline label when the source names them.
_SOCIETY_MARKERS = (
    "acc/aha",
    "acc ",
    "aha ",
    "ada",
    "kdigo",
    "ags",
    "beers",
    "nccn",
    "who",
    "idsa",
    "chest",
    "heart failure society",
)

_PUBLIC_HOST_SUFFIXES = (
    "fda.gov",
    "dailymed.nlm.nih.gov",
    "open.fda.gov",
    "cdc.gov",
    "uspreventiveservicestaskforce.org",
    "nih.gov",
    "nlm.nih.gov",
    "ncbi.nlm.nih.gov",
    "mothertobaby.org",
    "clinicaltrials.gov",
    "gov",
)


def _blob(item: dict) -> str:
    parts = [
        item.get("source"),
        item.get("source_type"),
        item.get("type"),
        item.get("citation"),
        item.get("match_type"),
        item.get("evidence_tier"),
    ]
    return " ".join(str(p) for p in parts if p).lower()


def _url(item: dict) -> str:
    return str(item.get("reference_url") or item.get("url") or "").strip()


def sanitize_reference_url(url: str | None) -> str | None:
    """Return a diligence-safe URL, or None when truncated/proxy/placeholder.

    Also rewrites Penn library proxy hosts to the public FDA host when possible.
    """
    if not url or not isinstance(url, str):
        return None
    cleaned = url.strip().rstrip(".,);]")
    if not cleaned.startswith("http"):
        return None
    if " " in cleaned:
        return None
    if cleaned.endswith("-"):
        return None
    if re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/0(?:\D|$)", cleaned, re.I):
        return None

    # Penn proxy → public FDA host (authoring PDFs sometimes embed proxy links).
    proxy_match = re.match(
        r"https?://www-fda-gov\.proxy\.library\.upenn\.edu(/.*)?$",
        cleaned,
        re.I,
    )
    if proxy_match:
        path = proxy_match.group(1) or ""
        if path.endswith("-") or not path:
            return None
        cleaned = f"https://www.fda.gov{path}"

    if "proxy.library" in cleaned.lower() or ".proxy." in cleaned.lower():
        return None

    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if not host or "." not in host or host.endswith("-"):
        return None
    if not parsed.scheme.startswith("http"):
        return None
    return cleaned


_URL_IN_TEXT_RE = re.compile(r"https?://[^\s\"'<>\]]+")
_CROSS_REF_URL_RE = re.compile(
    r"\s*(?:View In Article\s*\|\s*)?Cross Reference\s*\(\s*(https?://[^)\s\"]+)\s*[)\"]?",
    re.I,
)
_CROSS_REF_EMPTY_RE = re.compile(
    r"\s*(?:View In Article\s*\|\s*)?Cross Reference\s*\(\s*\)?",
    re.I,
)
_VIEW_IN_ARTICLE_RE = re.compile(r"\s*View In Article(?:\s*\|\s*)?", re.I)
_PROXY_FRAGMENT_RE = re.compile(
    r"(?:https?://)?[A-Za-z0-9._-]*proxy\.library\.upenn\.edu[^\s\"'<>\]]*",
    re.I,
)
_AVAILABLE_AT_EMPTY_RE = re.compile(r"\s*Available at:\s*(?=(?:View In Article|$|\.|\"))", re.I)
_ELSEVIER_BOILERPLATE_RE = re.compile(
    r"\s*DRUG CLASS OVERVIEW\b.*?(?:Clinical References|All rights reserved\.)",
    re.I | re.S,
)
# Truncated exports often cut mid-boilerplate; drop chrome but keep trailing prose.
_ELSEVIER_TRUNCATED_RE = re.compile(
    r"\s*DRUG CLASS OVERVIEW\b.*?Information Provided by Elsevier Drug Information"
    r"(?:\s*\(see details(?:\s*\()*)?",
    re.I | re.S,
)
_ELSEVIER_HEADER_TAIL_RE = re.compile(r"\s*DRUG CLASS OVERVIEW\b.*$", re.I | re.S)
_EMPTY_PARENS_RE = re.compile(r"\s*\(\s*\)")
_LEADING_JUNK_RE = re.compile(r"^[\s(\"|']+")



def scrub_citation_text(text: str | None) -> str | None:
    """Remove ClinicalKey/Elsevier UI chrome and invalid/proxy URL fragments."""
    if not text or not isinstance(text, str):
        return text
    out = text

    # Keep the linked URL; drop ClinicalKey "Cross Reference (...)" chrome.
    out = _CROSS_REF_URL_RE.sub(r" \1", out)
    out = _CROSS_REF_EMPTY_RE.sub(" ", out)
    out = _VIEW_IN_ARTICLE_RE.sub(" ", out)
    out = _ELSEVIER_BOILERPLATE_RE.sub(" ", out)
    out = _ELSEVIER_TRUNCATED_RE.sub(" ", out)
    out = _ELSEVIER_HEADER_TAIL_RE.sub(" ", out)

    def _replace_url(match: re.Match[str]) -> str:
        return sanitize_reference_url(match.group(0)) or ""

    out = _URL_IN_TEXT_RE.sub(_replace_url, out)
    out = _PROXY_FRAGMENT_RE.sub("", out)
    out = _AVAILABLE_AT_EMPTY_RE.sub(" ", out)
    out = _EMPTY_PARENS_RE.sub("", out)
    out = re.sub(r"\s*\|\s*", " ", out)
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([.,;:])", r"\1", out)
    out = _LEADING_JUNK_RE.sub("", out)
    return out.strip(" |\"'") or None


def is_public_url(url: str | None) -> bool:
    url = sanitize_reference_url(url)
    if not url:
        return False
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    if not host:
        return False
    return any(host == suffix or host.endswith("." + suffix) or host.endswith(suffix) for suffix in _PUBLIC_HOST_SUFFIXES)


def is_blocked_display_source(text: str | None) -> bool:
    lower = (text or "").lower()
    return any(marker in lower for marker in _BLOCKED_DISPLAY_MARKERS)


def is_public_source_text(text: str | None) -> bool:
    lower = (text or "").lower()
    return any(marker in lower for marker in _PUBLIC_MARKERS)


def is_named_society_source(text: str | None) -> bool:
    lower = f" {(text or '').lower()} "
    return any(marker in lower for marker in _SOCIETY_MARKERS)


def classify_evidence_source(item: dict | None) -> str:
    """Return 'public' | 'society' | 'blocked' | 'internal'."""
    item = item or {}
    blob = _blob(item)
    url = _url(item)

    if is_blocked_display_source(blob) or is_blocked_display_source(url):
        # A blocked name with a public URL is still blocked as *attribution*,
        # but the URL may be kept when we rewrite the display source.
        return "blocked"
    if is_public_source_text(blob) or is_public_url(url):
        return "public"
    if is_named_society_source(blob):
        return "society"
    if any(
        token in blob
        for token in (
            "openrx",
            "monitoring standard",
            "clinical monitoring",
            "derived clinical",
            "structured clinical rule",
            "curated",
        )
    ):
        return "internal"
    return "internal"


def guideline_type_label(source: str, source_type: str) -> str:
    """Diligence-safe type label — never bare 'Clinical Guideline'."""
    if source_type and source_type not in {"guideline", "Clinical Guideline"}:
        if source_type == "label":
            return "Drug Label"
        if source_type == "monitoring_standard":
            return "Monitoring standard"
        return source_type.replace("_", " ").title()

    lower = (source or "").lower()
    if is_public_source_text(lower) and any(t in lower for t in ("fda", "dailymed", "openfda")):
        return "Drug Label"
    if is_named_society_source(source) or any(t in lower for t in ("cdc", "uspstf")):
        return "Clinical Guideline"
    if "monitoring" in lower:
        return "Monitoring standard"
    return "Clinical reference"


def apply_shippable_source_guard(item: dict | None) -> dict | None:
    """Rewrite or drop an evidence row so shipped UI never cites licensed aggregators.

    Returns a display-ready dict (does not mutate the input), or None when the
    row has no honest shippable attribution left.
    """
    if not item:
        return None

    out = dict(item)
    # Drop truncated / proxy / placeholder URLs before classification.
    for key in ("reference_url", "url"):
        if key in out:
            sanitized = sanitize_reference_url(out.get(key))
            if sanitized:
                out[key] = sanitized
            else:
                out.pop(key, None)

    source = str(out.get("source") or "").strip() or "Clinical reference"
    url = _url(out)
    kind = classify_evidence_source(out)

    if kind == "blocked":
        # Never ship ClinicalKey / Lexicomp / UpToDate / pharmacist-curated as the visible source.
        if is_public_url(url):
            # Prefer naming the public host when the link is DailyMed / FDA.
            url_l = url.lower()
            if "dailymed" in url_l or "open.fda.gov" in url_l or "fda.gov" in url_l:
                out["source"] = "FDA DailyMed"
                out["source_type"] = "label"
            else:
                out["source"] = "Curated clinical rule (public reference)"
                out["source_type"] = "retrieved"
            out["reference_url"] = url
            out["url"] = url
            out["shippable"] = True
            out["shippable_rewrite"] = "blocked_to_public_url"
        else:
            # Keep the clinical finding; strip non-shippable provenance.
            out["source"] = "OpenRx curated clinical rule"
            out["source_type"] = "monitoring_standard"
            out.pop("reference_url", None)
            out.pop("url", None)
            out["shippable"] = True
            out["shippable_rewrite"] = "blocked_stripped"
        out["type"] = guideline_type_label(out["source"], out.get("source_type") or "")
        return out

    if kind == "public":
        out["source"] = source
        out["shippable"] = True
        out["type"] = guideline_type_label(source, out.get("source_type") or out.get("type") or "")
        return out

    if kind == "society":
        out["source"] = source
        out["shippable"] = True
        # Society guidelines may use a public society homepage fallback.
        out["type"] = "Clinical Guideline"
        return out

    # Internal / vague
    out["source"] = source if source.lower() != "clinical guideline" else "Clinical reference"
    out["shippable"] = True
    out["type"] = guideline_type_label(out["source"], out.get("source_type") or "monitoring_standard")
    if is_blocked_display_source(url):
        out.pop("reference_url", None)
        out.pop("url", None)
    return out


def filter_shippable_evidence(items: list[dict] | None) -> list[dict]:
    """Apply the guard to a list; drop empty rows."""
    guarded: list[dict] = []
    for item in items or []:
        row = apply_shippable_source_guard(item)
        if row and (row.get("source") or row.get("excerpt") or row.get("citation")):
            guarded.append(row)
    return guarded
