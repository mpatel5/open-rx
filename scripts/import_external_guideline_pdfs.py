#!/usr/bin/env python3
"""Import clinical guideline PDFs from an external archive into governed Guidelines/ intake."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.evidence.acquisition.document_store import slugify

DEFAULT_SOURCE_ROOT = Path("/Users/miteshpatel/Desktop/openrx-guideline-pdfs")
DEFAULT_MANIFEST = DEFAULT_SOURCE_ROOT / "_manifest.json"
DEFAULT_REPORT = PROJECT_ROOT / "data" / "mappings" / "external_guideline_import_manifest.json"

SPECIALTY_DOMAIN = {
    "Pain": "pain",
    "Preventive Care": "preventive",
    "Medication Optimization": "medication_optimization",
    "Infectious Disease": "infectious",
    "Critical Care": "critical_care",
    "Emergency Medicine": "emergency_medicine",
    "Kidney": "nephrology",
    "Neurology": "neurology",
    "Hepatology": "hepatology",
    "Psychiatry": "psychiatry",
    "Cardiovascular": "cardiology",
    "Dermatology": "dermatology",
}

EXCLUDE = re.compile(
    r"(annual report|comment letter|bipartisan letter|testimony|position statement on|"
    r"ethics opinion|ethics committee|grading form|scoring rubric|nomination|release form|"
    r"poster|handout|infographic|toolkit|slide set|educational slide|implementation guide|"
    r"change package|heat map|checklist|letter to |white paper|e[_ -]?m guide|"
    r"medicare physician fee|mpfs|federation letter|senate finance|"
    r"conflict of interest|methodology manual|endorsements|relationships with industry|"
    r"education catalog|view the|download the|here\.pdf|print version|"
    r"let'?s talk about|habl[eé]moslo|comenzar a tomar|patient.family information|"
    r"stakeholder letter|joint.*message|see the letter|grant by|awarded a|kick off|"
    r"book chapter|abbreviations|sample abstract|data brief|special report on the first five|"
    r"communicating about overuse|unnecessary tests and procedures|well-being|burnout|"
    r"parity-poster|find dsm|manual for well-being|recommended resources for trainees|"
    r"comparison of telehealth|definitions of psychiatric beds|financing of psychiatric|"
    r"historic and contemporary|population variables|community system contributors|"
    r"creating models for estimating|alert legislators|alerted state officials|"
    r"process for managing conflicts|clinical policies previously endorsed|"
    r"strategic priorities|gifts to physicians|motor vehicle safety|"
    r"cruise ship health care guidelines|military emergency medical|"
    r"physician medical direction of ems education|emergency physician contractual|"
    r"availability of diagnostic resources|circadian rhythms|"
    r"writing admission and transition orders|resource utilization in the emergency|"
    r"social work and case management|state of the art.*observation units|"
    r"guidelines for credentialing|principles of screening|evaluation and treatment of minors|"
    r"physical and cognitive skills required|expedited partner therapy|"
    r"optimizing pediatric patient safety in the emergency care setting|"
    r"appropriate and safe utilization of helicopter|"
    r"a guide to caring for patients who identify as transgender|"
    r"prehospital blood administration|sub-dissociative dose ketamine|"
    r"use of high-sensitivity cardiac troponin|use of peak expiratory flow|"
    r"addressing and mitigating implicit bias|crisis management in natural disasters|"
    r"lvad complications|chronically ill adult presentation|pediatric presentation|"
    r"icu-liberation-infographic|icu centers of excellence|"
    r"full_report_2024|joint_statement|letter_from_plante|"
    r"corrections to the management|psc partners statement|telehealth stakeholder|"
    r"aasld psc guidance support statement|"
    r"cvc |av access|algorithm cvc|dialysis facility|home dialysis|"
    r"vascular access|infection prevention.*cvc|monitoring and detection|"
    r"conservative and pharmacologic management|interventional management|"
    r"persons who |pregnant persons|perinatal mental|download part|download report|"
    r"download poster|download_\.pdf|rfm trustee|select opinions|"
    r"apa commentary|apa recommendations for reporters|principles and procedures for handling complaints|"
    r"covid-19 related opinions|child and adolescent psychiatric beds|"
    r"https_www\.cdc\.gov|document_2020|pdf_4f9cb967|pdf_67f7546c|pdf_file|"
    r"u\.s\. preventive services task force announces|clinical practice guidelines we can trust|"
    r"clinical practice update: notable|issues final recommendation statement on screening for|"
    r"adverse childhood experiences|from epi to policy|patient review and restriction|"
    r"prescription drug overdose data statistics|academic detailing to enhance overdose prevention|"
    r"pdf of this issue|eng_bbfa6604|esp_73b1638d|unnecessary tests|"
    r"eng\.pdf$|esp\.pdf$|databrief|"
    r"clinical practice and administrative guidelines frequently asked|"
    r"sccm.*sop manual|engaging hospital leaders|mitigating sepsis-related diagnostic|"
    r"implementing the hour-1 bundle|icu liberation bundle data collection|"
    r"forty-five hospitals|100_000 grant|sccm has been awarded|"
    r"idsa.*comment letter|idsa.*medicare|idsa.*bipartisan|idsa.*senate|idsa.*ama |"
    r"idsa.*cy20|idsa.*white paper|idsa.*updated e.?m|idsa.*acip letter|"
    r"aan.*toolkit|aan.*summary of evidence|aan.*systematic review protocol|"
    r"aan.*patient summary|aan.*clinician summary|aan.*companion|"
    r"aan.*measurement set|aan.*quality measure|aan.*consensus statement on|"
    r"aan.*practice advisory|aan.*practice parameter update$|"
    r"guideline process manual|quality improvement in practice slides|"
    r"best practices for surgeons)",
    re.I,
)

INCLUDE_STRONG = re.compile(
    r"(clinical practice guideline|practice guideline|guideline for the|guidelines for the|"
    r"final recommendation bulletin|quick guide for|antibiotic timing framework|"
    r"critical care of the burn patient|community-acquired pneumonia.*pathway|"
    r"meningococcal b vaccination|pneumococcal vaccination|hpv vaccination|"
    r"prescribing opioids for pain|5 questions to ask your doctor|"
    r"kdoqi.*guideline|clinical guideline|treatment guideline|"
    r"management of acute liver failure|hepatitis [abc].*guideline|"
    r"clinical policy statement|clinical policy on|"
    r"-cp\.pdf$|tier4_allowlist)",
    re.I,
)


@dataclass(frozen=True)
class ImportPlan:
    source_path: Path
    destination_path: Path
    title: str
    domain: str
    organization: str
    document_slug: str
    sha256: str
    status: str
    notes: str | None = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_evidence_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    evidence_root = PROJECT_ROOT / "data" / "evidence"
    if not evidence_root.exists():
        return hashes
    for source_pdf in evidence_root.rglob("source.pdf"):
        hashes[sha256_file(source_pdf)] = str(source_pdf.parent.relative_to(evidence_root))
    return hashes


def is_clinical_guideline(doc: dict[str, Any], source_path: Path) -> bool:
    title = doc.get("title") or ""
    blob = f"{title} {source_path.name} {doc.get('note') or ''}"
    if EXCLUDE.search(blob):
        return False
    if doc.get("note") == "tier4_allowlist":
        return True
    if INCLUDE_STRONG.search(blob):
        return True
    society_id = doc.get("society_id")
    if society_id == "acep" and source_path.name.lower().endswith("-cp.pdf"):
        return True
    if society_id == "idsa" and re.search(r"clinical pathway|practice guideline", blob, re.I):
        return True
    if society_id == "aan" and re.search(
        r"guideline|practice guideline|summary of evidence-based guideline", blob, re.I
    ):
        if re.search(r"download a pdf summary|guideline process manual", blob, re.I):
            return False
        return True
    if society_id == "aasld" and re.search(r"practice guideline|guideline", blob, re.I):
        return True
    if society_id == "nkf_kdoqi" and re.search(r"kdoqi.*guideline|clinical practice guideline", blob, re.I):
        return True
    return False


def build_document_slug(doc: dict[str, Any], source_path: Path) -> str:
    society_id = doc.get("society_id")
    if society_id == "acep" and source_path.name.lower().endswith("-cp.pdf"):
        return slugify(source_path.stem.replace("-cp", ""), max_len=90)
    title = doc.get("title") or doc.get("filename") or "document"
    year = doc.get("year_guess")
    base = slugify(title, max_len=90)
    if year and str(year) not in base:
        base = f"{base}_{year}"
    return base


def plan_imports(
    *,
    source_root: Path,
    manifest_path: Path,
) -> list[ImportPlan]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    evidence_hashes = load_evidence_hashes()
    plans: list[ImportPlan] = []
    destination_seen: dict[str, str] = {}

    for doc in manifest.get("documents", []):
        rel_path = doc.get("path")
        if not rel_path:
            continue
        source_path = source_root / rel_path
        if not source_path.exists():
            continue
        if not is_clinical_guideline(doc, source_path):
            continue

        domain = SPECIALTY_DOMAIN.get(doc.get("specialty") or "", slugify(doc.get("specialty") or "misc"))
        organization = doc.get("society_id") or slugify(doc.get("society") or "organization")
        document_slug = build_document_slug(doc, source_path)
        destination = PROJECT_ROOT / "Guidelines" / domain / organization / document_slug / "source.pdf"
        destination_key = str(destination)
        if destination_key in destination_seen:
            raise ValueError(
                f"Multiple source PDFs map to {destination_key}: "
                f"{destination_seen[destination_key]} and {source_path}"
            )
        destination_seen[destination_key] = str(source_path)

        file_hash = doc.get("sha256") or sha256_file(source_path)
        if file_hash in evidence_hashes:
            plans.append(
                ImportPlan(
                    source_path=source_path,
                    destination_path=destination,
                    title=doc.get("title") or source_path.stem,
                    domain=domain,
                    organization=organization,
                    document_slug=document_slug,
                    sha256=file_hash,
                    status="skipped_existing_evidence",
                    notes=f"Already in data/evidence/{evidence_hashes[file_hash]}",
                )
            )
            continue
        if destination.exists():
            existing_hash = sha256_file(destination)
            if existing_hash == file_hash:
                plans.append(
                    ImportPlan(
                        source_path=source_path,
                        destination_path=destination,
                        title=doc.get("title") or source_path.stem,
                        domain=domain,
                        organization=organization,
                        document_slug=document_slug,
                        sha256=file_hash,
                        status="skipped_already_present",
                    )
                )
            else:
                raise ValueError(f"Destination exists with different content: {destination}")
            continue

        plans.append(
            ImportPlan(
                source_path=source_path,
                destination_path=destination,
                title=doc.get("title") or source_path.stem,
                domain=domain,
                organization=organization,
                document_slug=document_slug,
                sha256=file_hash,
                status="planned",
            )
        )
    return plans


def execute_imports(plans: list[ImportPlan], *, dry_run: bool) -> list[ImportPlan]:
    executed: list[ImportPlan] = []
    for plan in plans:
        if plan.status != "planned":
            executed.append(plan)
            continue
        if dry_run:
            executed.append(plan)
            continue

        before_hash = sha256_file(plan.source_path)
        if before_hash != plan.sha256:
            executed.append(
                replace(
                    plan,
                    status="failed",
                    notes="Source hash changed since planning.",
                )
            )
            continue

        plan.destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(plan.source_path), str(plan.destination_path))
        after_hash = sha256_file(plan.destination_path)
        if after_hash != before_hash:
            raise ValueError(f"Hash mismatch after move for {plan.source_path}")

        meta_source = plan.source_path.with_suffix(".meta.json")
        if meta_source.exists():
            shutil.move(str(meta_source), str(plan.destination_path.parent / "import.meta.json"))

        executed.append(
            replace(
                plan,
                sha256=after_hash,
                status="imported",
            )
        )
    return executed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import external clinical guideline PDFs into Guidelines/")
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    plans = plan_imports(source_root=args.source_root, manifest_path=args.manifest)
    executed = execute_imports(plans, dry_run=not args.execute)

    report = {
        "generated_at": utc_now_iso(),
        "dry_run": not args.execute,
        "source_root": str(args.source_root),
        "entries": [
            {
                "source_path": str(entry.source_path),
                "destination_path": str(entry.destination_path.relative_to(PROJECT_ROOT)),
                "title": entry.title,
                "domain": entry.domain,
                "organization": entry.organization,
                "document_slug": entry.document_slug,
                "sha256": entry.sha256,
                "status": entry.status,
                "notes": entry.notes,
            }
            for entry in executed
        ],
        "summary": {
            "planned": sum(1 for entry in executed if entry.status == "planned"),
            "imported": sum(1 for entry in executed if entry.status == "imported"),
            "skipped": sum(1 for entry in executed if entry.status.startswith("skipped")),
            "failed": sum(1 for entry in executed if entry.status == "failed"),
        },
    }

    if args.execute:
        DEFAULT_REPORT.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            "planned={planned} imported={imported} skipped={skipped} failed={failed}".format(
                **report["summary"]
            )
        )
        for entry in report["entries"]:
            if entry["status"] == "planned":
                print(f"PLAN {entry['source_path']} -> {entry['destination_path']}")
            elif entry["status"] == "imported":
                print(f"MOVE {entry['source_path']} -> {entry['destination_path']}")
            else:
                print(f"{entry['status'].upper()} {entry['source_path']} ({entry.get('notes')})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
