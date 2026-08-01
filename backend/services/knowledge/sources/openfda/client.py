"""openFDA API client with pagination and deterministic query serialization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator

from backend.services.knowledge.sources.http_client import GovernedHttpClient, HttpClientConfig
from backend.services.knowledge.sources.openfda.config import OpenFdaConfig, openfda_config_from_env


@dataclass
class OpenFdaPage:
    results: list[dict[str, Any]]
    skip: int
    limit: int
    total: int | None
    meta: dict[str, Any]


class OpenFdaClient:
    def __init__(self, config: OpenFdaConfig | None = None, http_client: GovernedHttpClient | None = None) -> None:
        self.config = config or openfda_config_from_env()
        self.http = http_client or GovernedHttpClient(
            HttpClientConfig(
                api_key=self.config.api_key,
                timeout_seconds=self.config.timeout_seconds,
            )
        )

    def paginate(
        self,
        endpoint_url: str,
        *,
        search: str | None = None,
        limit: int | None = None,
        max_pages: int | None = None,
    ) -> Iterator[OpenFdaPage]:
        page_size = limit or self.config.page_size
        skip = 0
        pages_read = 0
        while True:
            params: dict[str, Any] = {"limit": page_size, "skip": skip}
            if search:
                params["search"] = search
            response = self.http.get(endpoint_url, params=params)
            if response.status_code == 404:
                return
            payload = response.json()
            results = list(payload.get("results") or [])
            meta = dict(payload.get("meta") or {})
            total = None
            results_meta = meta.get("results") or {}
            if isinstance(results_meta, dict):
                total = results_meta.get("total")
            yield OpenFdaPage(
                results=results,
                skip=skip,
                limit=page_size,
                total=total,
                meta=meta,
            )
            pages_read += 1
            if not results:
                return
            if max_pages is not None and pages_read >= max_pages:
                return
            if total is not None and skip + len(results) >= int(total):
                return
            skip += len(results)
