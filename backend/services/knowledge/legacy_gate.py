"""Gate legacy curated clinical engines when governed-only mode is required."""

from __future__ import annotations

from typing import Any, Callable, TypeVar

from backend.services.knowledge.snapshot import governed_clinical_mode, require_governed_knowledge

T = TypeVar("T")


def empty_safety_report() -> dict[str, Any]:
    return {"findings": [], "interactions": [], "conflicts": [], "contraindications": []}


def maybe_run_legacy(clinical_callable: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """
    Skip legacy curated clinical evaluation when governed-only mode is enabled.

    Generic infrastructure (RxNorm normalization, calculators, retrieval) should
    call this wrapper only around clinical finding emitters — not around parsing.
    """
    mode = governed_clinical_mode()
    if mode == "governed":
        return empty_safety_report()  # type: ignore[return-value]
    return clinical_callable(*args, **kwargs)


def legacy_clinical_enabled() -> bool:
    return governed_clinical_mode() != "governed"


def governed_only_active() -> bool:
    return require_governed_knowledge()
