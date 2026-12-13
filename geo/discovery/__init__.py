"""Automatic source discovery through documented search APIs.

Results are search-discovered sources. They are never AI-provided citations and
are stored with origin "search_discovered".
"""
from __future__ import annotations

import logging
import urllib.robotparser
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

import requests

from geo.config import GeoSettings, get_geo_settings
from geo.providers.base import domain_of, safe_error_message

log = logging.getLogger("geo.discovery")


class DiscoveryError(Exception):
    pass


@dataclass
class SourceHit:
    title: str
    url: str
    snippet: str = ""
    domain: str = ""
    provider: str = ""
    score: Optional[float] = None


def _check(r: requests.Response, name: str, secrets: list[str]) -> None:
    if r.status_code in (401, 403):
        raise DiscoveryError(f"{name}: the API key was rejected or the quota is exhausted (HTTP {r.status_code}).")
    if r.status_code == 429:
        raise DiscoveryError(f"{name}: rate limit reached. Try again later.")
    if r.status_code >= 400:
        detail = safe_error_message(r, secrets)
        raise DiscoveryError(f"{name}: the search API returned HTTP {r.status_code}. {detail}".strip())


def _hits(items: list[tuple], provider: str) -> list[SourceHit]:
    out, seen = [], set()
    for title, url, snippet, score in items:
        if not url or urlparse(url).scheme not in ("http", "https") or url in seen:
            continue
        seen.add(url)
        out.append(SourceHit(title=(title or "")[:300], url=url, snippet=(snippet or "")[:500], domain=domain_of(url), provider=provider, score=score))
    return out


def search_tavily(query: str, key: str, count: int, timeout: int) -> list[SourceHit]:
    r = requests.post("https://api.tavily.com/search", headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                      json={"query": query, "max_results": min(count, 20), "search_depth": "basic"}, timeout=timeout)
    _check(r, "Tavily", [key])
    data = r.json()
    return _hits([(x.get("title"), x.get("url"), x.get("content"), x.get("score")) for x in data.get("results", [])], "tavily")[:count]


def search_brave(query: str, key: str, count: int, timeout: int) -> list[SourceHit]:
    r = requests.get("https://api.search.brave.com/res/v1/web/search", headers={"X-Subscription-Token": key, "Accept": "application/json"},
                     params={"q": query, "count": min(count, 20)}, timeout=timeout)
    _check(r, "Brave Search", [key])
    return _hits([(x.get("title"), x.get("url"), x.get("description"), None) for x in r.json().get("web", {}).get("results", [])], "brave")[:count]


def search_google_cse(query: str, key: str, cx: str, count: int, timeout: int) -> list[SourceHit]:
    r = requests.get("https://www.googleapis.com/customsearch/v1", params={"key": key, "cx": cx, "q": query, "num": min(count, 10)}, timeout=timeout)
    _check(r, "Google Programmable Search", [key, cx])
    return _hits([(x.get("title"), x.get("link"), x.get("snippet"), None) for x in r.json().get("items", [])], "google_cse")[:count]


def available_providers(s: Optional[GeoSettings] = None) -> list[str]:
    return (s or get_geo_settings()).search_configured()


def discover(query: str, provider: Optional[str] = None, count: int = 10, settings: Optional[GeoSettings] = None) -> list[SourceHit]:
    s = settings or get_geo_settings()
    avail = s.search_configured()
    if not avail:
        raise DiscoveryError("No search provider is configured. Add TAVILY_API_KEY or BRAVE_API_KEY (or Google CSE keys) in secrets.")
    if not (query or "").strip():
        raise DiscoveryError("Enter a search query.")
    choice = provider or (s.discovery_provider if s.discovery_provider in avail else avail[0])
    if choice not in avail:
        raise DiscoveryError(f"{choice} is not configured.")
    count = max(1, min(int(count), 20))
    try:
        if choice == "tavily":
            return search_tavily(query, s.tavily_api_key, count, 30)
        if choice == "brave":
            return search_brave(query, s.brave_api_key, count, 30)
        return search_google_cse(query, s.google_cse_api_key, s.google_cse_id, count, 30)
    except DiscoveryError:
        raise
    except requests.exceptions.Timeout:
        raise DiscoveryError(f"{choice}: the search request timed out.") from None
    except requests.exceptions.RequestException as exc:
        raise DiscoveryError(f"{choice}: network error ({type(exc).__name__}).") from None
    except (ValueError, AttributeError):
        raise DiscoveryError(f"{choice}: unreadable response.") from None


def allowed_by_robots(url: str, user_agent: str = "AICitationAnalyser", timeout: int = 8) -> bool:
    """Respect robots.txt before an automated fetch of a search-discovered page.

    When robots.txt cannot be read the fetch is allowed, as most crawlers do, but a
    clear Disallow always blocks it. User-selected pages are fetched by the original collector.
    """
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        r = requests.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=timeout, headers={"User-Agent": user_agent})
        if r.status_code >= 400:
            return True
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(r.text.splitlines())
        return rp.can_fetch(user_agent, url)
    except Exception:
        return True
