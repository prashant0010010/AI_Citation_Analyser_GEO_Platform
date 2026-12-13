"""Small shared helpers (time, text, safe logging)."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Iterable

log = logging.getLogger("geo")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if dt else ""


def clean_text(s: Any, max_len: int = 5000) -> str:
    s = "" if s is None else str(s)
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    return s.strip()[:max_len]


def redact(text: str, secrets: Iterable[str]) -> str:
    """Remove any secret value from a string before it is logged or shown."""
    out = text or ""
    for sec in secrets:
        if sec and len(sec) >= 6:
            out = out.replace(sec, "[redacted]")
    return out


def pct(n: float, d: float) -> float | None:
    return round(100.0 * n / d, 1) if d else None
