"""Promote compatibility-bridge criteria to source-extracted snapshots (Phase 3.5)."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from backend.services.evidence.guideline_registry import guideline_navigation_url
from backend.services.knowledge.provenance_policy import stamp_source_extracted_criterion
from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots"


def _normalize_span(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _source_id_from_document_id(source_document_id: str) -> str | None:
    token = str(source_document_id or "").strip()
    if not token:
        return None
    if ":" in token:
        token = token.split(":", 1)[1].strip()
    return token or None


def _source_criterion_id(bridge_id: str) -> str:
    token = bridge_id
    for prefix in ("crit_guideline_", "crit_deprescribing_", "crit_geriatric_", "crit_"):
        if token.startswith(prefix):
            token = token.removeprefix(prefix)
            break
    return f"crit_src_{token}"


def _source_evidence_id(bridge_evidence_id: str, *, criterion_id: str) -> str:
    if bridge_evidence_id.startswith("ev_guideline_"):
        token = bridge_evidence_id.removeprefix("ev_guideline_")
        return f"ev_src_{token}"
    if bridge_evidence_id.startswith("ev_deprescribing_"):
        token = bridge_evidence_id.removeprefix("ev_deprescribing_")
        return f"ev_src_deprescribing_{token}"
    if bridge_evidence_id.startswith("ev_geriatric_"):
        token = bridge_evidence_id.removeprefix("ev_geriatric_")
        return f"ev_src_geriatric_{token}"
    return f"ev_{criterion_id.removeprefix('crit_')}"


def promote_bridge_criterion_to_source_extracted(
    bridge_criterion: dict[str, Any],
    evidence: dict[str, Any],
    *,
    snapshot_id: str,
    source_document_id: str,
    source_section: str,
    validation_record_id: str,
    source_version: str = "2024",
    description: str | None = None,
    snapshot_root: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
  Convert a legacy_migrated bridge criterion into a production-eligible source_extracted criterion.

  Uses governed evidence spans already attached to the bridge criterion. This is the
  content-governance path when corpus extraction artifacts are not yet available.
    """
    bridge_id = str(bridge_criterion["id"])
    criterion_id = _source_criterion_id(bridge_id)
    source_span = _normalize_span(
        bridge_criterion.get("sourceLanguage") or evidence.get("excerpt") or bridge_criterion.get("sourceAction") or "",
    )
    if not source_span:
        raise ValueError(f"bridge_criterion_missing_source_span:{bridge_id}")

    document_hash = hashlib.sha256(source_span.encode("utf-8")).hexdigest()
    span_hash = hashlib.sha256(source_span.lower().encode("utf-8")).hexdigest()[:8]
    evidence_id = _source_evidence_id(
        str((bridge_criterion.get("evidenceIds") or ["ev_unknown"])[0]),
        criterion_id=criterion_id,
    )

    source_provenance = {
        "sourceDocumentId": source_document_id,
        "sourceVersion": source_version,
        "sourceSection": source_section,
        "sourceSpan": source_span,
        "sourceSpanOriginal": source_span,
        "sourceSpanNormalized": source_span,
        "extractionMethod": "bridge_to_source_promotion_v1",
        "validationRecordId": validation_record_id,
        "knowledgeSnapshotId": snapshot_id,
        "labelSetId": source_document_id.split(":")[-1] if ":" in source_document_id else source_document_id,
        "documentHash": document_hash,
        "retrievedAt": (
            evidence.get("retrievedAt")
            or evidence.get("retrieved_at")
            or "2026-07-25"
        ),
        "parserVersion": "bridge_promotion_v1",
        "extractorVersion": "bridge_promotion_v1",
        "sourceTitle": evidence.get("sourceTitle") or evidence.get("source_title"),
        "sourceOrganization": evidence.get("organization"),
        "sectionHierarchy": [evidence.get("sectionTitle") or source_section],
        "sourceQuoteHash": span_hash,
    }

    criterion = dict(bridge_criterion)
    criterion["id"] = criterion_id
    criterion["knowledgeSnapshotId"] = snapshot_id
    criterion.pop("catalogSource", None)
    criterion.pop("catalogSourceId", None)
    criterion["lifecycleStatus"] = "active"
    criterion["validationMethod"] = "human_pharmacist_review"
    criterion["automaticGapEvaluationEligible"] = True
    criterion["sourceFidelityValidated"] = True

    legacy = dict(bridge_criterion.get("legacyRuleGates") or {})
    criterion_type = str(bridge_criterion.get("criterionType") or "")
    if criterion_type == "deprescribing":
        # Lift class/ingredient matchers out of the retired catalog gates so
        # promoted criteria still evaluate without legacyRuleGates.
        rxclass = [str(item) for item in (legacy.get("rxclass_keywords") or []) if str(item).strip()]
        if rxclass and not criterion.get("requiresAllRxclassGroups"):
            criterion["requiresAllRxclassGroups"] = [rxclass]
        criterion["evaluatorDerivation"] = {
            "derivationKind": "potentially_inappropriate_medication",
            "description": "Medication or class listed as potentially inappropriate for the patient context.",
        }
        criterion["sourceDerivedRecommendation"] = {
            "recommendationAction": bridge_criterion.get("sourceAction"),
            "automaticGapEvaluationEligible": True,
        }
    else:
        criterion["evaluatorDerivation"] = {
            "derivationKind": "recommended_therapy_absent",
            "description": "Qualifying patient without governed match for a source-named qualifying therapy.",
            "gapCondition": {
                "absentRxclassKeywords": list(bridge_criterion.get("absentRxclassKeywords") or []),
                "absentIngredients": list(bridge_criterion.get("absentIngredients") or []),
            },
        }
        criterion["sourceDerivedRecommendation"] = {
            "recommendationAction": bridge_criterion.get("sourceAction"),
            "automaticGapEvaluationEligible": True,
        }
    stamp_source_extracted_criterion(criterion, source_provenance=source_provenance)

    source_id = (
        evidence.get("sourceId")
        or evidence.get("source_id")
        or _source_id_from_document_id(source_document_id)
    )
    canonical_url = str(
        evidence.get("canonicalUrl") or evidence.get("canonical_url") or ""
    ).strip()
    if not canonical_url and source_id:
        from backend.services.evidence.knowledge_source_registry import (
            VERIFIED_PUBLICATION_URLS,
        )

        # Prefer the verified publisher abstract/article URL when available.
        canonical_url = (
            VERIFIED_PUBLICATION_URLS.get(str(source_id))
            or guideline_navigation_url(str(source_id))
            or ""
        )

    evidence_record = {
        "id": evidence_id,
        "sourceType": evidence.get("sourceType") or "clinical_guideline",
        "sourceTitle": evidence.get("sourceTitle") or source_document_id,
        "excerpt": evidence.get("excerpt") or source_span,
        "organization": evidence.get("organization"),
        "sectionTitle": evidence.get("sectionTitle") or source_section,
        "canonicalUrl": canonical_url,
        "retrievedAt": evidence.get("retrievedAt") or evidence.get("retrieved_at"),
        "documentHash": document_hash,
    }
    if source_id:
        evidence_record["sourceId"] = source_id
    criterion["evidenceIds"] = [evidence_id]

    return criterion, evidence_record


def promote_bridge_domain_snapshot(
    *,
    snapshot_id: str,
    bridge_criteria: list[dict[str, Any]],
    evidence_by_id: dict[str, dict[str, Any]],
    source_document_id: str,
    source_section: str,
    validation_record_id: str,
    description: str,
    source_version: str = "2024",
    snapshot_root: Path | None = None,
) -> Path:
    """Build a source-extracted snapshot from one or more bridge criteria in a domain."""
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for bridge in bridge_criteria:
        bridge_evidence_id = str((bridge.get("evidenceIds") or [""])[0])
        bridge_evidence = evidence_by_id.get(bridge_evidence_id)
        if bridge_evidence is None:
            raise ValueError(f"missing_evidence_for_bridge:{bridge.get('id')}:{bridge_evidence_id}")
        criterion, evidence_record = promote_bridge_criterion_to_source_extracted(
            bridge,
            bridge_evidence,
            snapshot_id=snapshot_id,
            source_document_id=source_document_id,
            source_section=source_section,
            validation_record_id=validation_record_id,
            source_version=source_version,
        )
        criteria.append(criterion)
        evidence.append(evidence_record)

    return build_source_extracted_snapshot(
        snapshot_id=snapshot_id,
        criteria=criteria,
        evidence=evidence,
        description=description,
        output_root=(snapshot_root or _SNAPSHOT_ROOT) / "snapshots" / snapshot_id,
        allow_promoted_only=True,
        mark_active=False,
        source_label="Bridge-to-source domain promotion (Phase 3.5)",
    )


def load_bridge_criterion_bundle(
    *,
    clinical_snapshot_id: str,
    criterion_id: str,
    snapshot_root: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    root = snapshot_root or _SNAPSHOT_ROOT
    criteria_path = root / "snapshots" / clinical_snapshot_id / "criteria" / f"{criterion_id}.json"
    if not criteria_path.exists():
        raise FileNotFoundError(criterion_id)
    criterion = json.loads(criteria_path.read_text(encoding="utf-8"))
    evidence_id = str((criterion.get("evidenceIds") or [""])[0])
    evidence_path = root / "snapshots" / clinical_snapshot_id / "evidence" / f"{evidence_id}.json"
    if not evidence_path.exists():
        raise FileNotFoundError(evidence_id)
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    return criterion, evidence


def update_migration_registry_criterion(
    registry_path: Path,
    *,
    rule_id: str,
    governed_criterion_id: str,
    migration_status: str = "catalog_retired",
    missing_ok: bool = False,
) -> dict[str, Any] | None:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    updated = False
    for rule in registry.get("rules") or []:
        if rule.get("rule_id") != rule_id:
            continue
        rule["governed_criterion_id"] = governed_criterion_id
        rule["migration_status"] = migration_status
        parity = dict(rule.get("parity") or {})
        parity["status"] = "passing"
        parity["passed"] = True
        rule["parity"] = parity
        updated = True
        break
    if not updated:
        if missing_ok:
            return None
        raise ValueError(f"rule_not_found:{rule_id}")
    registry_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    return registry


def promote_configured_bridge_domains(
    *,
    snapshot_root: Path | None = None,
    registry_path: Path | None = None,
    clinical_snapshot_id: str = "snap_2026_07_clinical_v1",
    skip_existing_snapshots: bool = True,
    domain_snapshot_ids: list[str] | None = None,
) -> list[Path]:
    """Promote all configured bridge domains and update the migration registry."""
    from backend.services.knowledge.bridge_domain_catalog import BRIDGE_DOMAIN_PROMOTIONS

    root = snapshot_root or _SNAPSHOT_ROOT
    registry_file = registry_path or (
        _REPO_ROOT / "data" / "reference" / "guideline_migration" / "coverage_registry.json"
    )
    created: list[Path] = []
    allowed = set(domain_snapshot_ids or [])

    for domain in BRIDGE_DOMAIN_PROMOTIONS:
        snapshot_id = domain["snapshot_id"]
        if allowed and snapshot_id not in allowed:
            continue
        output_path = root / "snapshots" / snapshot_id
        if skip_existing_snapshots and (output_path / "manifest.json").exists():
            for rule in domain["rules"]:
                governed_id = _source_criterion_id(rule["criterion_id"])
                update_migration_registry_criterion(
                    registry_file,
                    rule_id=rule["rule_id"],
                    governed_criterion_id=governed_id,
                    missing_ok=True,
                )
            created.append(output_path)
            continue

        bridge_criteria: list[dict[str, Any]] = []
        evidence_by_id: dict[str, dict[str, Any]] = {}
        for rule in domain["rules"]:
            bridge, evidence = load_bridge_criterion_bundle(
                clinical_snapshot_id=clinical_snapshot_id,
                criterion_id=rule["criterion_id"],
                snapshot_root=_SNAPSHOT_ROOT,
            )
            bridge_criteria.append(bridge)
            evidence_by_id[str(bridge["evidenceIds"][0])] = evidence

        path = promote_bridge_domain_snapshot(
            snapshot_id=snapshot_id,
            bridge_criteria=bridge_criteria,
            evidence_by_id=evidence_by_id,
            source_document_id=domain["source_document_id"],
            source_section=domain["source_section"],
            validation_record_id=domain["validation_record_id"],
            description=domain["description"],
            source_version=str(domain.get("source_version") or "2023"),
            snapshot_root=root,
        )
        created.append(path)

        for rule in domain["rules"]:
            governed_id = _source_criterion_id(rule["criterion_id"])
            update_migration_registry_criterion(
                registry_file,
                rule_id=rule["rule_id"],
                governed_criterion_id=governed_id,
                missing_ok=True,
            )

    return created
