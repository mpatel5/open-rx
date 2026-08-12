"""Reusable HTTP client for governed source synchronization."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass
class HttpClientConfig:
    api_key: str | None = None
    api_key_param: str = "api_key"
    timeout_seconds: float = 30.0
    max_retries: int = 4
    base_backoff_seconds: float = 0.5
    rate_limit_status_codes: tuple[int, ...] = (429,)
    require_https: bool = True


@dataclass
class HttpResponse:
    status_code: int
    headers: dict[str, str]
    body: bytes
    url: str

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


_API_KEY_QUERY_RE = re.compile(r"([?&]api_key=)[^&]+", re.IGNORECASE)


def redact_sensitive_url(url: str, api_key: str | None = None) -> str:
    """Remove authentication parameters from URLs for logging and exceptions."""
    if not isinstance(url, str):
        url = str(url) if url is not None else ""
    redacted = _API_KEY_QUERY_RE.sub(r"\1[REDACTED]", url)
    if api_key:
        redacted = redacted.replace(str(api_key), "[REDACTED]")
    return redacted


def _assert_https_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"governed_http_requires_https:{parsed.scheme or 'missing'}")


class GovernedHttpClient:
    def __init__(self, config: HttpClientConfig | None = None) -> None:
        self.config = config or HttpClientConfig()

    def serialize_params(self, params: dict[str, Any]) -> str:
        normalized = {key: str(value) for key, value in sorted(params.items())}
        query = urllib.parse.urlencode(normalized)
        if self.config.api_key:
            separator = "&" if query else ""
            query = f"{query}{separator}{self.config.api_key_param}={urllib.parse.quote(self.config.api_key)}"
        return query

    def get(self, url: str, *, params: dict[str, Any] | None = None) -> HttpResponse:
        if self.config.require_https:
            _assert_https_url(url)
        query = self.serialize_params(params or {})
        request_url = f"{url}?{query}" if query else url
        if self.config.require_https:
            _assert_https_url(request_url.split("?", 1)[0])
        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                request = urllib.request.Request(
                    request_url,
                    headers={"User-Agent": "OpenRx-GovernedSourceSync/1.0"},
                )
                with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                    body = response.read()
                    headers = {key.lower(): value for key, value in response.headers.items()}
                    resolved_url = getattr(response, "url", None)
                    if not isinstance(resolved_url, str) or not resolved_url:
                        resolved_url = request_url
                    return HttpResponse(
                        status_code=response.status,
                        headers=headers,
                        body=body,
                        url=redact_sensitive_url(resolved_url, self.config.api_key),
                    )
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code in self.config.rate_limit_status_codes and attempt < self.config.max_retries:
                    time.sleep(self.config.base_backoff_seconds * (2 ** attempt))
                    continue
                error_url = exc.url if isinstance(getattr(exc, "url", None), str) else request_url
                raise urllib.error.HTTPError(
                    redact_sensitive_url(error_url, self.config.api_key),
                    exc.code,
                    exc.msg,
                    exc.hdrs,
                    exc.fp,
                ) from exc
            except urllib.error.URLError as exc:
                last_error = exc
                if attempt < self.config.max_retries:
                    time.sleep(self.config.base_backoff_seconds * (2 ** attempt))
                    continue
                raise
        if last_error is not None:
            raise last_error
        raise RuntimeError("governed_http_request_failed")
