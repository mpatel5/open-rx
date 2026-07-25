"""
OpenRx Module: Pregnancy Safety

Architecture (parallel to allergy)
----------------------------------
• DailyMed = FDA label pregnancy / CI / specific populations (authoritative label)
• MotherToBaby = reproductive evidence / fact sheets
• MedlinePlus = patient drug page when pregnancy / avoid-in-pregnancy cues are present

Finding rule
------------
When the patient is pregnant, fire a Reproductive Safety finding when DailyMed
OR MotherToBaby OR MedlinePlus (pregnancy cues in title/summary) supports
concern. Agreement is not required; a missing source never suppresses.
When several hit, attach all as evidence.

Display copy (patient-facing recommendation / excerpt)
------------------------------------------------------
Rank available excerpts by contraindication-style strength signals
(e.g. "do not take if pregnant", "may harm the fetus", "fetal toxicity",
"discontinue when pregnancy is detected", boxed warning) over uncertainty
language ("not known", first-trimester "it's not known if…").
The strongest excerpt leads the card; softer MotherToBaby nuance stays as
supporting evidence when present.
When strength ties, prefer MotherToBaby > DailyMed > MedlinePlus.

RETRIEVED
---------
• Guideline RAG (MotherToBaby / DailyMed) when indexed
• Live MotherToBaby fact sheets (WordPress API)
• Local / remote DailyMed pregnancy-relevant sections
• MedlinePlus Connect drug page + page pregnancy text (OR source when
  pregnancy cues present; Connect summaries alone are often insufficient)

NOTE
----
No curated pregnancy dosing catalog. Any one source can fire; display copy
follows warning strength, not a blind MotherToBaby-first preference.
"""

from __future__ import annotations

from backend.models.evidence_domains import EvidenceDomain, EvidenceSource
from backend.services.evidence.dailymed import dailymed_drug_info_url, normalize_dailymed_reference_url
from backend.services.evidence.mothertobaby import (
    ATTRIBUTION as MOTHERTOBABY_ATTRIBUTION,
    fetch_mothertobaby_record,
    lookup_mothertobaby_sheet,
    mothertobaby_indicates_pregnancy_concern,
)
from backend.services.evidence.reproductive_rag import retrieve_reproductive_evidence
from backend.services.findings.emitter import (
    emit_finding,
    evidence_from_label,
    evidence_from_retrieved,
    finding_to_legacy_dict,
)
from backend.services.optimization.therapeutic_alternatives import (
    attach_therapeutic_alternatives_to_pregnancy_dose_findings,
)
from backend.services.reports.clinical_text import truncate_excerpt
from backend.services.clinical.allergy_detection import _normalize
from backend.services.clinical.contraindication_detection import _pregnancy_applicable
from backend.services.clinical.pregnancy_copy_strength import (
    pick_strongest_copy_candidate,
    pregnancy_copy_strength,
    select_strongest_pregnancy_excerpt,
)

FACT_SHEETS_INDEX = "https://mothertobaby.org/fact-sheets/"

_PREGNANCY_MARKERS = (
    "pregnan",
    "teratogen",
    "fetal",
    "embryo",
    "birth defect",
    "abortifacient",
    "reproductive potential",
)

# Pregnancy / avoid-in-pregnancy cues on MedlinePlus title/summary (not any page hit).
MEDLINEPLUS_PREGNANCY_CUES = (
    "pregnan",  # pregnancy, pregnant
    "fetal",
    "fetus",
    "birth defect",
    "teratogen",
    "trimester",
    "embryo",
    "miscarriage",
    "congenital",
    "kernicterus",
    "avoid if you are pregnant",
    "do not take if you are pregnant",
    "talk to your doctor if you are pregnant",
    "talk to your healthcare provider if you are pregnant",
    "tell your doctor if you are pregnant",
    "before taking this medicine if you are pregnant",
)


def _dailymed_url_for_drug(drug_name: str | None, med: dict | None = None) -> str | None:
    """Resolve a drug-specific DailyMed drugInfo URL from local dose docs."""
    ingredient = _normalize(
        (med or {}).get("generic_name")
        or drug_name
        or (med or {}).get("raw_name")
        or ""
    )
    if not ingredient:
        return None
    try:
        from backend.dose_rule_db import load_dose_documents, resolve_dose_document

        docs = load_dose_documents() or {}
        _key, doc = resolve_dose_document(ingredient, docs)
        if not doc:
            doc = docs.get(ingredient) or {}
    except Exception:
        doc = {}
    return normalize_dailymed_reference_url(
        setid=doc.get("setid") or (med or {}).get("setid"),
        reference_url=doc.get("reference_url") or (med or {}).get("reference_url"),
        ingredient=ingredient,
    ) or dailymed_drug_info_url(doc.get("setid") or (med or {}).get("setid"))


def _append_dailymed_evidence(
    evidence: list,
    *,
    drug_name: str | None,
    med: dict | None = None,
    citation: str | None = None,
) -> list:
    """Add FDA DailyMed link alongside MotherToBaby / RAG evidence when available."""
    url = _dailymed_url_for_drug(drug_name, med)
    if not url:
        return evidence
    existing = {
        str(item.reference_url or "").lower()
        for item in evidence
        if getattr(item, "reference_url", None)
    }
    if url.lower() in existing:
        return evidence
    label_citation = (citation or "").strip() or "FDA DailyMed drug label"
    return list(evidence) + evidence_from_label(
        source="FDA DailyMed",
        reference_url=url,
        citation=label_citation,
        evidence_excerpt=label_citation,
    )


def _overall_severity(findings: list[dict]) -> str:
    if not findings:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1}
    return max(findings, key=lambda item: priority.get(item.get("severity", "low"), 0)).get(
        "severity",
        "high",
    )


def _severity_from_text(text: str) -> str:
    lower = (text or "").lower()
    if any(
        phrase in lower
        for phrase in (
            "contraindicated",
            "should not be used during pregnancy",
            "avoid use during pregnancy",
            "do not use during pregnancy",
            "do not take if you are pregnant",
            "do not take if pregnant",
            "not recommended in pregnancy",
            "not recommended during pregnancy",
            "abortifacient",
            "teratogen",
            "kernicterus",
            "fetal death",
            "fetal toxicity",
            "amniotic fluid",
            "may harm the fetus",
        )
    ):
        return "high"
    if any(
        phrase in lower
        for phrase in (
            "birth defects",
            "miscarriage",
            "serious adverse",
            "withdrawal",
            "monitor",
            "verify pregnancy",
            "embryofetal",
            "embryo-fetal",
            "congenital malformation",
            "after the first trimester",
        )
    ):
        return "moderate"
    if "not known" in lower or "unlikely to increase" in lower:
        return "low"
    return "moderate"


def _max_severity(*values: str | None) -> str:
    priority = {"high": 3, "moderate": 2, "low": 1, "none": 0}
    best = "moderate"
    best_rank = 0
    for value in values:
        rank = priority.get(str(value or "").lower(), 0)
        if rank > best_rank:
            best_rank = rank
            best = str(value).lower()
    return best


def _mothertobaby_url(drug_name: str | None, record: dict | None = None) -> str | None:
    sheet = lookup_mothertobaby_sheet(drug_name or "")
    if sheet and sheet.get("url"):
        return str(sheet["url"])
    if record:
        return record.get("reference_url") or record.get("database_url")
    return None


def _collect_dailymed_pregnancy_text(med: dict, drug_name: str) -> dict | None:
    """
    Gather pregnancy-relevant DailyMed text for a medication.

    Returns {excerpt, reference_url, setid, text} when pregnancy markers are
    present; otherwise None. Does not emit a finding.
    """
    ingredient = _normalize(drug_name)
    if not ingredient:
        return None
    try:
        from backend.dose_rule_db import load_dose_documents, resolve_dose_document

        docs = load_dose_documents() or {}
        _key, doc = resolve_dose_document(ingredient, docs)
        if not doc:
            doc = docs.get(ingredient) or {}
    except Exception:
        doc = {}

    chunks: list[str] = []
    sections = doc.get("label_sections") if isinstance(doc.get("label_sections"), dict) else {}
    for key in (
        "pregnancy",
        "contraindications",
        "boxed_warning",
        "warnings",
        "specific_populations",
        "use_in_specific_populations",
    ):
        value = sections.get(key)
        if isinstance(value, list):
            chunks.extend(str(part) for part in value if part)
        elif value:
            chunks.append(str(value))
    if doc.get("dosing_excerpt"):
        chunks.append(str(doc["dosing_excerpt"]))

    text = " ".join(chunks)
    lower = text.lower()
    if not any(marker in lower for marker in _PREGNANCY_MARKERS):
        # Local dose docs often store only dosing excerpts — fetch SPL sections
        # by catalog setid so pregnancy / embryofetal language is available.
        setid = str(doc.get("setid") or med.get("setid") or "").strip()
        if setid and not setid.startswith("fixture"):
            try:
                from backend.services.evidence.dailymed import fetch_label_sections

                fetched = fetch_label_sections(setid) or {}
            except Exception:
                fetched = {}
            if fetched and not fetched.get("error"):
                remote_chunks: list[str] = []
                for key in (
                    "pregnancy",
                    "contraindications",
                    "boxed_warning",
                    "warnings",
                    "use_in_specific_populations",
                    "lactation",
                ):
                    value = fetched.get(key)
                    if isinstance(value, list):
                        remote_chunks.extend(str(part) for part in value if part)
                    elif value:
                        remote_chunks.append(str(value))
                text = " ".join(remote_chunks)
                lower = text.lower()
                if doc.get("reference_url") is None and fetched.get("_reference_url"):
                    doc = {**doc, "reference_url": fetched.get("_reference_url")}
        if not any(marker in lower for marker in _PREGNANCY_MARKERS):
            return None

    excerpt = select_strongest_pregnancy_excerpt(text, max_length=420)
    if not excerpt:
        excerpt = truncate_excerpt(text, max_length=420)
        for marker in _PREGNANCY_MARKERS:
            idx = lower.find(marker)
            if idx >= 0:
                start = max(0, idx - 80)
                excerpt = truncate_excerpt(text[start:start + 420], max_length=420)
                break

    reference_url = normalize_dailymed_reference_url(
        setid=doc.get("setid") or med.get("setid"),
        reference_url=doc.get("reference_url") or med.get("reference_url"),
        ingredient=ingredient,
    ) or dailymed_drug_info_url(doc.get("setid") or med.get("setid"))

    return {
        "excerpt": excerpt,
        "reference_url": reference_url,
        "setid": doc.get("setid") or med.get("setid"),
        "text": text,
        "ingredient": ingredient,
    }


def _medlineplus_status_for_pregnancy(record: dict | None) -> str:
    """
    MedlinePlus pregnancy-concern flag from page pregnancy text + title/summary.

    supports   — pregnancy excerpt/summary or Connect cues discuss pregnancy
    unclear    — page exists but does not clearly discuss pregnancy
    unavailable — fetch failed / no page
    """
    if not record or not (record.get("reference_url") or record.get("database_url")):
        return "unavailable"

    text = _normalize(
        " ".join(
            str(record.get(key) or "")
            for key in (
                "pregnancy_excerpt",
                "pregnancy_summary",
                "summary_excerpt",
                "title",
                "document_title",
            )
        )
    )
    if not text:
        return "unclear"
    if any(cue in text for cue in MEDLINEPLUS_PREGNANCY_CUES):
        return "supports"
    return "unclear"


def medlineplus_indicates_pregnancy_concern(record: dict | None) -> bool:
    """True when MedlinePlus pregnancy text / title has pregnancy-related cues."""
    return _medlineplus_status_for_pregnancy(record) == "supports"


def _medlineplus_display_text(record: dict) -> str:
    """Prefer strongest span from page pregnancy text over Connect summary."""
    summary = str(record.get("pregnancy_summary") or "").strip()
    excerpt = str(record.get("pregnancy_excerpt") or "").strip()
    connect = str(record.get("summary_excerpt") or "").strip()
    from_summary = select_strongest_pregnancy_excerpt(summary) if summary else ""
    from_excerpt = select_strongest_pregnancy_excerpt(excerpt) if excerpt else ""
    from_connect = select_strongest_pregnancy_excerpt(connect) if connect else ""
    candidates = [text for text in (from_excerpt, from_summary, from_connect) if text]
    if not candidates:
        return (
            str(record.get("title") or record.get("document_title") or "").strip()
            or "Patient drug information discusses pregnancy considerations."
        )
    winner = pick_strongest_copy_candidate(
        [{"kind": "medlineplus", "text": text} for text in candidates]
    )
    return str((winner or {}).get("text") or candidates[0])


def _fetch_medlineplus_record(med: dict | None, drug_name: str | None) -> dict | None:
    med_name = (
        (med or {}).get("generic_name")
        or drug_name
        or (med or {}).get("raw_name")
        or ""
    )
    rxcui = (med or {}).get("rxcui")
    try:
        from backend.services.evidence.medlineplus import (
            enrich_medlineplus_pregnancy,
            fetch_medlineplus_drug,
        )

        record = fetch_medlineplus_drug(
            str(med_name),
            rxcui=str(rxcui) if rxcui else None,
        )
        return enrich_medlineplus_pregnancy(record)
    except Exception:
        return None


def enrich_pregnancy_finding_with_medlineplus(
    finding: dict,
    med: dict | None = None,
    *,
    record: dict | None = None,
) -> dict:
    """
    Attach MedlinePlus evidence to an established pregnancy finding.

    When MedlinePlus is the primary source (medlineplus_pregnancy), keep
    evidence_source MedlinePlus (card provenance shows source only). Otherwise
    keep MTB / DailyMed as primary when they won display-copy selection, and
    attach MedlinePlus as supporting patient education.
    """
    enriched = dict(finding)
    if record is None:
        record = _fetch_medlineplus_record(med, finding.get("medication") or finding.get("raw_name"))

    status = _medlineplus_status_for_pregnancy(record)
    enriched["medlineplus_status"] = status

    url = None
    if record:
        url = record.get("reference_url") or record.get("database_url")
    if url:
        title = (
            record.get("title")
            or record.get("document_title")
            or "Patient drug information"
        )
        is_primary = (
            enriched.get("match_type") == "medlineplus_pregnancy"
            or enriched.get("evidence_source") == EvidenceSource.MEDLINEPLUS
        )
        supporting = [{
            "source": "MedlinePlus",
            "title": title,
            "url": url,
            "reference_url": url,
            "excerpt": (
                record.get("pregnancy_excerpt")
                or record.get("summary_excerpt")
            ),
            "role": "primary" if is_primary else "patient_education",
            "section": "Patient drug information",
        }]
        enriched["supporting_references"] = [] if is_primary else supporting
        # Append MedlinePlus evidence row when not already present.
        evidence = list(enriched.get("evidence") or [])
        existing_urls = {
            str(item.get("reference_url") or item.get("url") or "").lower()
            for item in evidence
            if isinstance(item, dict)
        }
        mp_excerpt = (
            record.get("pregnancy_excerpt")
            or record.get("summary_excerpt")
        )
        if url.lower() not in existing_urls:
            evidence.append({
                "source": "MedlinePlus",
                "source_type": "retrieved",
                "reference_url": url,
                "citation": title,
                "evidence_excerpt": mp_excerpt,
                "confidence": "moderate",
                "section": "Patient drug information",
                "role": "primary" if is_primary else "patient_education",
                "document_title": title,
            })
            enriched["evidence"] = evidence
        elif mp_excerpt:
            # Upgrade an existing MedlinePlus row with pregnancy excerpt text.
            for item in evidence:
                if not isinstance(item, dict):
                    continue
                item_url = str(
                    item.get("reference_url") or item.get("url") or ""
                ).lower()
                if item_url != url.lower():
                    continue
                existing_excerpt = str(item.get("evidence_excerpt") or "")
                if pregnancy_copy_strength(mp_excerpt) >= pregnancy_copy_strength(
                    existing_excerpt
                ):
                    item["evidence_excerpt"] = mp_excerpt
            enriched["evidence"] = evidence
    else:
        enriched["supporting_references"] = enriched.get("supporting_references") or []
        if status != "supports":
            enriched["medlineplus_status"] = "unavailable"

    # Prefer stronger clinical primary when MTB / DailyMed established the finding.
    if not enriched.get("evidence_domain"):
        enriched["evidence_domain"] = EvidenceDomain.REPRODUCTIVE_SAFETY
    match = str(enriched.get("match_type") or "").lower()
    if match == "medlineplus_pregnancy":
        enriched["evidence_source"] = EvidenceSource.MEDLINEPLUS
        return enriched

    primary = enriched.get("evidence_source")
    if not primary or primary == EvidenceSource.MEDLINEPLUS:
        source_text = str(enriched.get("source") or "").lower()
        if match == "dailymed_pregnancy" or "dailymed" in source_text or "fda" in source_text:
            enriched["evidence_source"] = EvidenceSource.DAILYMED
        elif match == "mothertobaby_record" or "mothertobaby" in source_text:
            enriched["evidence_source"] = EvidenceSource.MOTHERTOBABY
        else:
            enriched["evidence_source"] = EvidenceSource.MOTHERTOBABY

    return enriched


def _dailymed_pregnancy_fallback(med: dict, drug_name: str) -> dict | None:
    """Use local DailyMed dose text when RAG + MotherToBaby concern are unavailable."""
    hit = _collect_dailymed_pregnancy_text(med, drug_name)
    if not hit:
        return None

    excerpt = hit["excerpt"]
    reference_url = hit["reference_url"]
    ingredient = hit["ingredient"]

    mothertobaby_url = _mothertobaby_url(drug_name)
    evidence = evidence_from_label(
        source="FDA DailyMed",
        reference_url=reference_url or "",
        citation=excerpt,
        evidence_excerpt=excerpt,
    )
    # Attach MotherToBaby sheet as supporting discussion link when known.
    if mothertobaby_url and mothertobaby_url != reference_url:
        evidence = evidence + evidence_from_retrieved(
            source=MOTHERTOBABY_ATTRIBUTION,
            reference_url=mothertobaby_url,
            citation="MotherToBaby pregnancy fact sheet",
            evidence_excerpt="MotherToBaby pregnancy fact sheet",
        )

    finding = emit_finding(
        category="pregnancy",
        severity=_severity_from_text(excerpt),
        recommendation=excerpt,
        rationale="pregnancy",
        evidence=evidence,
        confidence="medium",
        medication=drug_name,
        display_name=med.get("raw_name"),
        rule_id=f"dailymed_pregnancy_{ingredient}",
        engine="pregnancy_dosing",
        match_type="dailymed_pregnancy",
        reference_url=reference_url,
        evidence_domain=EvidenceDomain.REPRODUCTIVE_SAFETY,
        evidence_source=EvidenceSource.DAILYMED,
        legacy_finding_type="pregnancy_safety",
        extra={
            "matched_condition": "pregnancy",
            "dailymed": {
                "setid": hit.get("setid"),
                "database_url": reference_url,
            },
            "mothertobaby": {"database_url": mothertobaby_url} if mothertobaby_url else None,
        },
    )
    return finding_to_legacy_dict(
        finding,
        legacy_fields={
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "source": "FDA DailyMed",
            "reference_url": reference_url,
            "evidence_source": EvidenceSource.DAILYMED,
            "evidence_domain": EvidenceDomain.REPRODUCTIVE_SAFETY,
        },
    )


def _finding_from_rag(med: dict, drug_name: str, rag: dict) -> dict:
    recommendation = rag.get("excerpt") or rag.get("text") or ""
    reference_url = rag.get("reference_url") or FACT_SHEETS_INDEX
    source = rag.get("source") or "Guideline evidence"
    evidence = evidence_from_retrieved(
        source=source,
        reference_url=reference_url,
        citation=recommendation,
    )
    evidence = _append_dailymed_evidence(
        evidence,
        drug_name=drug_name,
        med=med,
        citation=recommendation,
    )
    # If RAG hit DailyMed, also attach MotherToBaby sheet URL when known.
    mtb_url = _mothertobaby_url(drug_name)
    if mtb_url and mtb_url.lower() != str(reference_url or "").lower():
        if not any(
            str(getattr(item, "reference_url", "") or "").lower() == mtb_url.lower()
            for item in evidence
        ):
            evidence = evidence_from_retrieved(
                source=MOTHERTOBABY_ATTRIBUTION,
                reference_url=mtb_url,
                citation=recommendation,
            ) + evidence
    source_lower = str(source or "").lower()
    primary_source = (
        EvidenceSource.DAILYMED
        if "dailymed" in source_lower or "fda" in source_lower
        else EvidenceSource.MOTHERTOBABY
    )
    finding = emit_finding(
        category="pregnancy",
        severity=_severity_from_text(recommendation),
        recommendation=recommendation,
        rationale="pregnancy",
        evidence=evidence,
        confidence="high",
        medication=drug_name,
        display_name=med.get("raw_name"),
        rule_id=f"rag_pregnancy_{_normalize(drug_name)}",
        engine="pregnancy_dosing",
        match_type="guideline_rag",
        reference_url=reference_url,
        evidence_domain=EvidenceDomain.REPRODUCTIVE_SAFETY,
        evidence_source=primary_source,
        legacy_finding_type="pregnancy_safety",
        extra={
            "matched_condition": "pregnancy",
            "rag": {
                "document_title": rag.get("document_title"),
                "similarity": rag.get("similarity"),
                "guideline_id": rag.get("guideline_id"),
            },
        },
    )
    return finding_to_legacy_dict(
        finding,
        legacy_fields={
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "source": source,
            "reference_url": reference_url,
            "evidence_source": primary_source,
            "evidence_domain": EvidenceDomain.REPRODUCTIVE_SAFETY,
        },
    )


def _mothertobaby_display_text(mothertobaby: dict) -> str:
    """Prefer strongest span from full summary over a soft truncated excerpt."""
    summary = str(mothertobaby.get("pregnancy_summary") or "").strip()
    excerpt = str(mothertobaby.get("pregnancy_excerpt") or "").strip()
    from_summary = select_strongest_pregnancy_excerpt(summary) if summary else ""
    from_excerpt = select_strongest_pregnancy_excerpt(excerpt) if excerpt else ""
    if not from_summary:
        return from_excerpt
    if not from_excerpt:
        return from_summary
    if pregnancy_copy_strength(from_summary) >= pregnancy_copy_strength(from_excerpt):
        return from_summary
    return from_excerpt


def _finding_from_mothertobaby(med: dict, drug_name: str, mothertobaby: dict) -> dict:
    recommendation = _mothertobaby_display_text(mothertobaby)
    reference_url = (
        _mothertobaby_url(drug_name, mothertobaby)
        or mothertobaby.get("reference_url")
        or mothertobaby.get("database_url")
        or FACT_SHEETS_INDEX
    )
    evidence = evidence_from_retrieved(
        source=MOTHERTOBABY_ATTRIBUTION,
        reference_url=reference_url,
        citation=recommendation,
        evidence_excerpt=recommendation,
        last_updated=mothertobaby.get("last_modified"),
    )
    evidence = _append_dailymed_evidence(
        evidence,
        drug_name=drug_name,
        med=med,
        citation=None,
    )
    dailymed_url = _dailymed_url_for_drug(drug_name, med)
    severity = _max_severity(
        mothertobaby.get("pregnancy_severity"),
        _severity_from_text(recommendation),
    )
    finding = emit_finding(
        category="pregnancy",
        severity=severity,
        recommendation=recommendation,
        rationale="pregnancy",
        evidence=evidence,
        confidence="high",
        medication=drug_name,
        display_name=med.get("raw_name"),
        rule_id=f"mothertobaby_{_normalize(drug_name)}",
        engine="pregnancy_dosing",
        match_type="mothertobaby_record",
        reference_url=reference_url,
        evidence_domain=EvidenceDomain.REPRODUCTIVE_SAFETY,
        evidence_source=EvidenceSource.MOTHERTOBABY,
        legacy_finding_type="pregnancy_safety",
        extra={
            "matched_condition": "pregnancy",
            "mothertobaby": {
                "last_modified": mothertobaby.get("last_modified"),
                "intro_excerpt": mothertobaby.get("intro_excerpt"),
                "database_url": reference_url,
            },
            "dailymed": {"database_url": dailymed_url} if dailymed_url else None,
        },
    )
    return finding_to_legacy_dict(
        finding,
        legacy_fields={
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "source": "MotherToBaby",
            "reference_url": reference_url,
            "evidence_source": EvidenceSource.MOTHERTOBABY,
            "evidence_domain": EvidenceDomain.REPRODUCTIVE_SAFETY,
        },
    )


def _finding_from_medlineplus(med: dict, drug_name: str, record: dict) -> dict:
    """Emit a pregnancy finding when only MedlinePlus has pregnancy cues."""
    recommendation = _medlineplus_display_text(record)
    reference_url = record.get("reference_url") or record.get("database_url") or ""
    title = (
        record.get("title")
        or record.get("document_title")
        or "Patient drug information"
    )
    evidence = evidence_from_retrieved(
        source="MedlinePlus",
        reference_url=reference_url,
        citation=recommendation,
        evidence_excerpt=recommendation,
    )

    finding = emit_finding(
        category="pregnancy",
        severity=_severity_from_text(str(recommendation)),
        recommendation=recommendation,
        rationale="pregnancy",
        evidence=evidence,
        confidence="medium",
        medication=drug_name,
        display_name=med.get("raw_name"),
        rule_id=f"medlineplus_pregnancy_{_normalize(drug_name)}",
        engine="pregnancy_dosing",
        match_type="medlineplus_pregnancy",
        reference_url=reference_url,
        evidence_domain=EvidenceDomain.REPRODUCTIVE_SAFETY,
        evidence_source=EvidenceSource.MEDLINEPLUS,
        legacy_finding_type="pregnancy_safety",
        extra={
            "matched_condition": "pregnancy",
            "medlineplus": {
                "title": title,
                "database_url": reference_url,
                "pregnancy_excerpt": record.get("pregnancy_excerpt"),
            },
        },
    )
    return finding_to_legacy_dict(
        finding,
        legacy_fields={
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "source": "MedlinePlus",
            "reference_url": reference_url,
            "evidence_source": EvidenceSource.MEDLINEPLUS,
            "evidence_domain": EvidenceDomain.REPRODUCTIVE_SAFETY,
        },
    )


def _evidence_urls(finding: dict) -> set[str]:
    urls: set[str] = set()
    for item in finding.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("reference_url") or item.get("url") or "").strip().lower()
        if url:
            urls.add(url)
    return urls


def _append_evidence_row(
    finding: dict,
    *,
    source: str,
    reference_url: str | None,
    citation: str | None = None,
    role: str = "supporting",
    source_type: str = "retrieved",
) -> None:
    url = str(reference_url or "").strip()
    if not url:
        return
    if url.lower() in _evidence_urls(finding):
        return
    text = (citation or "").strip() or source
    evidence = list(finding.get("evidence") or [])
    evidence.append({
        "source": source,
        "source_type": source_type,
        "reference_url": url,
        "citation": text,
        "evidence_excerpt": text,
        "confidence": "moderate",
        "role": role,
    })
    finding["evidence"] = evidence


def _merge_pregnancy_source_evidence(
    finding: dict,
    *,
    med: dict,
    drug_name: str,
    mothertobaby: dict | None,
    dm_hit: dict | None,
    mp_record: dict | None,
    display_kind: str,
) -> dict:
    """Attach non-primary sources with their own excerpts as supporting evidence."""
    merged = dict(finding)

    if mothertobaby and display_kind != "mothertobaby":
        mtb_url = (
            _mothertobaby_url(drug_name, mothertobaby)
            or mothertobaby.get("reference_url")
            or mothertobaby.get("database_url")
        )
        mtb_text = _mothertobaby_display_text(mothertobaby)
        _append_evidence_row(
            merged,
            source=MOTHERTOBABY_ATTRIBUTION,
            reference_url=mtb_url,
            citation=mtb_text or None,
            role="supporting",
        )
        if mtb_url:
            merged["mothertobaby"] = {
                **(merged.get("mothertobaby") or {}),
                "database_url": mtb_url,
                "last_modified": mothertobaby.get("last_modified"),
            }

    if dm_hit and display_kind != "dailymed":
        _append_evidence_row(
            merged,
            source="FDA DailyMed",
            reference_url=dm_hit.get("reference_url"),
            citation=dm_hit.get("excerpt"),
            role="supporting",
            source_type="label",
        )
        if dm_hit.get("reference_url"):
            merged["dailymed"] = {
                **(merged.get("dailymed") or {}),
                "database_url": dm_hit.get("reference_url"),
                "setid": dm_hit.get("setid"),
            }
    elif display_kind != "dailymed":
        # URL-only DailyMed link when label text was not pregnancy-marked.
        merged_evidence = _append_dailymed_evidence(
            [],
            drug_name=drug_name,
            med=med,
            citation=None,
        )
        for item in merged_evidence:
            _append_evidence_row(
                merged,
                source=item.source,
                reference_url=item.reference_url,
                citation=item.citation,
                role="supporting",
                source_type="label",
            )

    if mp_record and display_kind != "medlineplus":
        mp_url = mp_record.get("reference_url") or mp_record.get("database_url")
        mp_text = _medlineplus_display_text(mp_record)
        if medlineplus_indicates_pregnancy_concern(mp_record) or mp_url:
            # Full MedlinePlus attach happens in enrich_*; ensure URL present.
            _append_evidence_row(
                merged,
                source="MedlinePlus",
                reference_url=mp_url,
                citation=mp_text
                or mp_record.get("pregnancy_excerpt")
                or mp_record.get("summary_excerpt"),
                role="patient_education",
            )

    # Lead card text is the strongest display excerpt selected upstream.
    return merged


def _apply_display_copy(finding: dict, *, text: str, kind: str) -> dict:
    """Override patient-facing recommendation with the strength-selected excerpt."""
    updated = dict(finding)
    display = select_strongest_pregnancy_excerpt(text) or text
    if display:
        updated["recommendation"] = display
        updated["severity"] = _max_severity(
            updated.get("severity"),
            _severity_from_text(display),
        )
    updated["display_copy_source"] = kind
    updated["display_copy_strength"] = pregnancy_copy_strength(display)
    return updated


def check_pregnancy_dosing(
    medications: list[dict],
    patient: dict | None = None,
) -> dict:
    patient = patient or {}

    if not _pregnancy_applicable(patient):
        return {
            "pregnancy_dose_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "patient_triggers_evaluated": [],
            "coverage_note": (
                "Pregnancy safety checks apply when pregnancy is documented on the patient profile."
            ),
        }

    findings: list[dict] = []
    for med in medications:
        if med.get("status") != "found":
            continue
        drug_name = med.get("generic_name") or med.get("raw_name")

        # Triple OR: DailyMed OR MotherToBaby OR MedlinePlus (pregnancy cues).
        # Agreement not required; missing sources never suppress.
        # Display copy: strongest warning language among available sources.
        mothertobaby = fetch_mothertobaby_record(drug_name)
        mtb_concern = mothertobaby_indicates_pregnancy_concern(mothertobaby)
        dm_hit = _collect_dailymed_pregnancy_text(med, drug_name)
        mp_record = _fetch_medlineplus_record(med, drug_name)
        mp_concern = medlineplus_indicates_pregnancy_concern(mp_record)

        candidates: list[dict] = []
        if mtb_concern and mothertobaby:
            mtb_text = _mothertobaby_display_text(mothertobaby)
            candidates.append({
                "kind": "mothertobaby",
                "text": mtb_text,
                "record": mothertobaby,
            })
        if dm_hit:
            candidates.append({
                "kind": "dailymed",
                "text": dm_hit.get("excerpt") or "",
                "record": dm_hit,
            })
        if mp_concern and mp_record:
            candidates.append({
                "kind": "medlineplus",
                "text": _medlineplus_display_text(mp_record),
                "record": mp_record,
            })

        finding: dict | None = None
        display_kind = ""
        winner = pick_strongest_copy_candidate(candidates)
        if winner:
            display_kind = str(winner["kind"])
            if display_kind == "mothertobaby":
                finding = _finding_from_mothertobaby(med, drug_name, mothertobaby)
            elif display_kind == "dailymed":
                finding = _dailymed_pregnancy_fallback(med, drug_name)
            else:
                finding = _finding_from_medlineplus(med, drug_name, mp_record)
            if finding:
                finding = _apply_display_copy(
                    finding,
                    text=str(winner.get("text") or ""),
                    kind=display_kind,
                )
                finding = _merge_pregnancy_source_evidence(
                    finding,
                    med=med,
                    drug_name=drug_name,
                    mothertobaby=mothertobaby if mtb_concern else None,
                    dm_hit=dm_hit,
                    mp_record=mp_record,
                    display_kind=display_kind,
                )
        else:
            rag = retrieve_reproductive_evidence(drug_name, topic="pregnancy")
            if rag and rag.get("reference_url") and rag.get("excerpt"):
                finding = _finding_from_rag(med, drug_name, rag)

        if finding:
            findings.append(
                enrich_pregnancy_finding_with_medlineplus(
                    finding,
                    med,
                    record=mp_record,
                )
            )

    attach_therapeutic_alternatives_to_pregnancy_dose_findings(
        findings,
        medications=medications,
        patient=patient,
    )

    return {
        "pregnancy_dose_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": findings,
        "patient_triggers_evaluated": ["pregnancy"],
        "pregnancy_trimester": patient.get("pregnancy_trimester"),
        "coverage_note": (
            "Pregnancy safety evaluated via DailyMed, MotherToBaby, and/or "
            "MedlinePlus (any one source can fire; patient-facing copy prefers "
            "the strongest contraindication-style language among available "
            "excerpts; multiple hits attach as evidence)."
        ),
    }
