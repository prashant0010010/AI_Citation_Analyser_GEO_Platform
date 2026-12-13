"""Provider abstraction for collecting AI answers.

Every provider returns the same ProviderResponse. A citation is recorded only
when the provider API actually returned it. Nothing is inferred or invented.
"""
from __future__ import annotations

import logging
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urlparse

import requests

from geo.util import redact, utcnow

log = logging.getLogger("geo.providers")
_sleep = time.sleep  # patched in tests


class ProviderError(Exception):
    """A user-safe provider failure. `kind` is one of: auth, rate_limit, server, bad_request, timeout, network, parse, config."""

    def __init__(self, message: str, kind: str = "server", retryable: bool = False, status: int | None = None):
        super().__init__(message)
        self.kind, self.retryable, self.status = kind, retryable, status


@dataclass
class Citation:
    url: str
    title: str = ""
    domain_hint: str = ""  # used when the URL is a provider redirect (Gemini grounding)
    cited_text: str = ""


@dataclass
class ProviderResponse:
    provider: str
    model: str
    text: str
    citations: list[Citation] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0
    collected_at: datetime = field(default_factory=utcnow)
    collection_method: str = ""
    raw_meta: dict[str, Any] = field(default_factory=dict)


_DOMAIN_RE = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$", re.I)


def domain_of(url: str, hint: str = "") -> str:
    """Registrable-ish host. Provider redirect hosts fall back to the hint (which is the real domain for Gemini)."""
    from utils.urls import registrable_domain

    host = (urlparse(url).hostname or "").lower() if url else ""
    redirect_hosts = ("vertexaisearch.cloud.google.com",)
    if (not host or host in redirect_hosts) and hint and _DOMAIN_RE.match(hint.strip()):
        return registrable_domain(hint.strip().lower())
    return registrable_domain(host) if host else ""


def safe_error_message(resp: requests.Response, secrets: list[str]) -> str:
    try:
        j = resp.json()
        msg = (j.get("error") or {}).get("message") if isinstance(j.get("error"), dict) else j.get("error") or j.get("message")
        return redact(str(msg or "")[:240], secrets)
    except Exception:
        return ""


class AnswerProvider(ABC):
    key = "base"
    display_name = "Base"
    supports_web_search = True
    method_notes = ""

    def __init__(self, api_key: str, model: str, timeout: int = 90, max_retries: int = 3,
                 use_web_search: bool = True, max_tokens: int = 1500, **options: Any) -> None:
        self._api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.use_web_search = use_web_search and self.supports_web_search
        self.max_tokens = max_tokens
        self.options = options

    # ---- to implement
    @property
    @abstractmethod
    def collection_method(self) -> str: ...

    @abstractmethod
    def _request(self, prompt: str) -> ProviderResponse: ...

    # ---- public
    def ask(self, prompt: str) -> ProviderResponse:
        if not (prompt or "").strip():
            raise ProviderError("The prompt is empty.", "bad_request")
        start = time.monotonic()
        resp = self._request(prompt.strip())
        resp.latency_ms = int((time.monotonic() - start) * 1000)
        resp.provider, resp.model = self.key, resp.model or self.model
        resp.collection_method = self.collection_method
        resp.collected_at = utcnow()
        return resp

    def ping(self) -> str:
        r = self.ask("Reply with the single word: ok")
        return "ok" if r.text else "empty response"

    # ---- shared HTTP with retry and safe errors
    def _post(self, url: str, headers: dict, body: dict) -> dict:
        attempt = 0
        while True:
            try:
                r = requests.post(url, headers=headers, json=body, timeout=self.timeout)
            except requests.exceptions.Timeout:
                err = ProviderError(f"{self.display_name}: the request timed out.", "timeout", True)
            except requests.exceptions.RequestException as exc:
                err = ProviderError(f"{self.display_name}: network error ({type(exc).__name__}).", "network", True)
            else:
                if r.status_code < 300:
                    try:
                        return r.json()
                    except ValueError:
                        raise ProviderError(f"{self.display_name}: the response was not valid JSON.", "parse") from None
                detail = safe_error_message(r, [self._api_key])
                suffix = f" Provider message: {detail}" if detail else ""
                if r.status_code in (401, 403):
                    raise ProviderError(f"{self.display_name}: the API key was rejected or lacks access (HTTP {r.status_code}).{suffix}", "auth", False, r.status_code)
                if r.status_code == 429 or r.status_code == 529:
                    err = ProviderError(f"{self.display_name}: rate limit or quota reached (HTTP {r.status_code}).{suffix}", "rate_limit", True, r.status_code)
                    err.retry_after = _retry_after(r)  # type: ignore[attr-defined]
                elif r.status_code >= 500:
                    err = ProviderError(f"{self.display_name}: the provider is temporarily unavailable (HTTP {r.status_code}).{suffix}", "server", True, r.status_code)
                else:
                    raise ProviderError(f"{self.display_name}: request rejected (HTTP {r.status_code}).{suffix}", "bad_request", False, r.status_code)
            if not err.retryable or attempt >= self.max_retries:
                raise err
            delay = getattr(err, "retry_after", None) or min(30.0, 2.0 ** attempt)
            log.warning("%s: %s Retrying in %.1fs (attempt %d of %d).", self.key, err.kind, delay, attempt + 1, self.max_retries)
            _sleep(min(delay, 60.0))
            attempt += 1


def _retry_after(r: requests.Response) -> Optional[float]:
    v = r.headers.get("retry-after")
    try:
        return float(v) if v else None
    except ValueError:
        return None


def dedupe_citations(items: list[Citation]) -> list[Citation]:
    seen, out = set(), []
    for c in items:
        k = c.url.strip()
        if k and k not in seen:
            seen.add(k)
            out.append(c)
    return out
