"""Input validation shared by the interface and the API."""
from __future__ import annotations

import re
from typing import Any, Optional

from geo.util import clean_text
from utils.urls import hostname, normalize_url


class ValidationError(ValueError):
    """Raised with a message that is safe to show to the user."""


KINDS = ("collection", "full_analysis")
REPORT_KINDS = ("on_demand", "weekly", "monthly")


def _req(value: Any, label: str, max_len: int) -> str:
    v = clean_text(value, max_len + 1)
    if not v:
        raise ValidationError(f"{label} is required.")
    if len(v) > max_len:
        raise ValidationError(f"{label} must be at most {max_len} characters.")
    return v


def _opt(value: Any, label: str, max_len: int) -> str:
    v = clean_text(value, max_len + 1)
    if len(v) > max_len:
        raise ValidationError(f"{label} must be at most {max_len} characters.")
    return v


def clean_list(values: Any, label: str, max_items: int = 20, max_len: int = 120) -> list[str]:
    if values is None or values == "":
        return []
    if isinstance(values, str):
        values = re.split(r"[\n,;]+", values)
    if not isinstance(values, (list, tuple)):
        raise ValidationError(f"{label} must be a list.")
    out, seen = [], set()
    for v in values:
        t = _opt(v, label, max_len)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    if len(out) > max_items:
        raise ValidationError(f"{label} can have at most {max_items} entries.")
    return out


def clean_website(value: Any, required: bool = False) -> str:
    v = clean_text(value, 600)
    if not v:
        if required:
            raise ValidationError("Website URL is required.")
        return ""
    url = normalize_url(v)
    if not hostname(url) or "." not in hostname(url):
        raise ValidationError("The website does not look like a valid address, for example https://www.example.com.")
    if len(url) > 500:
        raise ValidationError("The website URL is too long.")
    return url


def clean_domain(value: Any) -> str:
    v = clean_text(value, 300)
    if not v:
        return ""
    host = hostname(v)
    if not host or "." not in host:
        raise ValidationError(f"'{v}' is not a valid domain.")
    return host


def validate_project(data: dict, provider_keys: Optional[list[str]] = None, partial: bool = False) -> dict:
    """Return a cleaned dict. With partial=True only the supplied fields are validated."""
    out: dict = {}
    if not partial or "name" in data:
        out["name"] = _req(data.get("name"), "Project name", 120)
    if not partial or "brand" in data:
        out["brand"] = _req(data.get("brand"), "Target brand", 120)
    if not partial or "website" in data:
        out["website"] = clean_website(data.get("website"))
    if not partial or "aliases" in data:
        out["aliases"] = clean_list(data.get("aliases"), "Brand aliases")
    for f, ml in (("description", 2000), ("industry", 120), ("country", 80), ("market", 120)):
        if not partial or f in data:
            out[f] = _opt(data.get(f), f.capitalize(), ml)
    if not partial or "providers" in data:
        provs = clean_list(data.get("providers"), "Providers", 10, 40)
        provs = [p.lower() for p in provs]
        if provider_keys is not None:
            bad = [p for p in provs if p not in provider_keys]
            if bad:
                raise ValidationError(f"Unknown provider: {', '.join(bad)}.")
        out["providers"] = provs
    return out


def validate_competitor(data: dict) -> dict:
    return {"name": _req(data.get("name"), "Competitor name", 120), "domain": clean_domain(data.get("domain")),
            "aliases": clean_list(data.get("aliases"), "Competitor aliases")}


def validate_prompt(text: Any) -> str:
    return _req(text, "Prompt", 600)


def validate_choice(value: Any, allowed: tuple, label: str) -> str:
    v = clean_text(value, 40)
    if v not in allowed:
        raise ValidationError(f"{label} must be one of: {', '.join(allowed)}.")
    return v
