"""Configurable referral resource provider interface for intervention pathways."""

from __future__ import annotations

from typing import Any, Protocol


class ReferralResourceProvider(Protocol):
    def resolve_resources(
        self,
        *,
        provider_ref: str,
        context: dict[str, Any],
        patient_facts: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Return governed referral resource descriptors without hardcoded phone numbers."""


class ConfigurableResourceProvider:
    """Resolve referral destinations from governed configuration only."""

    def __init__(self, providers: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self._providers = providers or {}

    def resolve_resources(
        self,
        *,
        provider_ref: str,
        context: dict[str, Any],
        patient_facts: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        _ = context, patient_facts
        return list(self._providers.get(provider_ref) or [])


DEFAULT_RESOURCE_PROVIDER = ConfigurableResourceProvider()
