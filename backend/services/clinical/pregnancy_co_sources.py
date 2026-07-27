"""
Attach MotherToBaby / MedlinePlus co-sources to pregnancy-related findings.

Contraindication and reproductive engines can both emit pregnancy findings for
the same medicine. Patient actions dedupe by (medication, category), so the
winning row must still carry all co-equal reproductive Source links.
"""

from __future__ import annotations

from typing import Any

MOTHERTOBABY_ATTRIBUTION = "MotherToBaby, Organization of Teratology Information Specialists (OTIS)"


def is_pregnancy_related_entry(entry: dict[str, Any] | None) -> bool:
    if not isinstance(entry, dict):
        return False
    category = str(entry.get("category") or entry.get("finding_type") or "").lower()
    condition = str(entry.get("matched_condition") or "").lower()
    match_type = str(entry.get("match_type") or "").lower()
    if category in {"pregnancy", "pregnancy_safety"}:
        return True
    if condition == "pregnancy" or condition.startswith("pregnancy"):
        return True
    return match_type in {
        "mothertobaby_record",
        "medlineplus_pregnancy",
        "dailymed_pregnancy",
        "pregnancy_dose_rule",
        "guideline_rag",
        "label_contraindication",
        "curated_rule",
    } and (
        condition == "pregnancy"
        or category == "pregnancy"
        or "pregnan" in str(entry.get("recommendation") or "").lower()
    )


def _evidence_urls(entry: dict[str, Any]) -> set[str]:
    urls: set[str] = set()
    for item in entry.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("reference_url") or item.get("url") or "").strip().lower()
        if url:
            urls.add(url)
    return urls


def _append_evidence_row(
    entry: dict[str, Any],
    *,
    source: str,
    reference_url: str | None,
    citation: str | None = None,
    section: str | None = None,
    role: str = "co_source",
) -> None:
    url = str(reference_url or "").strip()
    if not url or url.lower() in _evidence_urls(entry):
        return
    text = (citation or "").strip() or source
    evidence = list(entry.get("evidence") or [])
    evidence.append({
        "source": source,
        "reference_url": url,
        "url": url,
        "citation": text,
        "evidence_excerpt": text,
        "section": section,
        "role": role,
    })
    entry["evidence"] = evidence


def attach_pregnancy_co_sources(entry: dict[str, Any]) -> dict[str, Any]:
    """Ensure pregnancy catalog rows include MotherToBaby when the sheet is known."""
    if not is_pregnancy_related_entry(entry):
        return entry

    updated = dict(entry)
    drug_name = (
        updated.get("medication")
        or updated.get("display_name")
        or updated.get("generic_name")
        or ""
    )

    try:
        from backend.services.evidence.mothertobaby import resolve_mothertobaby_reference

        mtb = resolve_mothertobaby_reference(str(drug_name))
    except Exception:
        mtb = None

    if mtb and mtb.get("reference_url"):
        mtb_url = str(mtb["reference_url"])
        excerpt = str(mtb.get("pregnancy_excerpt") or "").strip()
        _append_evidence_row(
            updated,
            source=MOTHERTOBABY_ATTRIBUTION,
            reference_url=mtb_url,
            citation=excerpt or "MotherToBaby pregnancy fact sheet",
            section="Pregnancy / breastfeeding fact sheet",
            role="co_source",
        )
        existing_mtb = updated.get("mothertobaby") if isinstance(updated.get("mothertobaby"), dict) else {}
        updated["mothertobaby"] = {
            **existing_mtb,
            "database_url": mtb_url,
            "reference_url": mtb_url,
            **({"pregnancy_excerpt": excerpt} if excerpt else {}),
        }

    return updated


def merge_pregnancy_action_evidence(primary: dict[str, Any], secondary: dict[str, Any]) -> dict[str, Any]:
    """Union evidence / mothertobaby when two pregnancy actions share med+category."""
    merged = dict(primary)
    seen = _evidence_urls(merged)
    for item in secondary.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("reference_url") or item.get("url") or "").strip().lower()
        if url and url in seen:
            continue
        if url:
            seen.add(url)
        merged.setdefault("evidence", []).append(item)

    if not merged.get("mothertobaby") and secondary.get("mothertobaby"):
        merged["mothertobaby"] = secondary["mothertobaby"]
    return merged
