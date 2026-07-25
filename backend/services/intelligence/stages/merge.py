"""Merge stage — combine legacy and governed findings."""

from __future__ import annotations

from backend.models.finding import Finding
from backend.services.knowledge.snapshot import governed_clinical_mode


def merge_findings(
    *,
    legacy_findings: list[Finding],
    governed_findings: list[Finding],
) -> list[Finding]:
    mode = governed_clinical_mode()
    if mode == "governed":
        return list(governed_findings)
    if mode == "parallel" and governed_findings:
        return list(legacy_findings) + list(governed_findings)
    return list(legacy_findings)
