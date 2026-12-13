"""Configuration for the GEO monitoring layer.

Values are read from environment variables first, then Streamlit secrets, so the
same names work locally (.env), on Streamlit Community Cloud (secrets) and on a
separate API host (environment). Nothing here ever logs or returns a secret.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, fields
from typing import Optional

from config.settings import BASE_DIR, _get, _get_bool, _get_int, is_real_key  # reuse the original loader

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "gemini": "gemini-2.5-flash",
    "anthropic": "claude-haiku-4-5",
    "perplexity": "sonar",
}


def _dotenv() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(BASE_DIR / ".env", override=False)
    except Exception:  # pragma: no cover
        pass


@dataclass(frozen=True)
class GeoSettings:
    database_url: str = ""
    app_password: str = ""
    allow_no_password: bool = False
    api_key: str = ""
    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    perplexity_api_key: str = ""
    openai_model: str = DEFAULT_MODELS["openai"]
    gemini_model: str = DEFAULT_MODELS["gemini"]
    anthropic_model: str = DEFAULT_MODELS["anthropic"]
    perplexity_model: str = DEFAULT_MODELS["perplexity"]
    anthropic_web_search_tool: str = "web_search_20250305"
    use_web_search: bool = True
    tavily_api_key: str = ""
    brave_api_key: str = ""
    google_cse_api_key: str = ""
    google_cse_id: str = ""
    discovery_provider: str = "auto"
    request_timeout: int = 90
    max_retries: int = 3
    max_answer_tokens: int = 1500
    api_cors_origins: str = ""
    public_api_url: str = ""

    def provider_key(self, provider: str) -> str:
        return getattr(self, f"{provider}_api_key", "")

    def provider_model(self, provider: str) -> str:
        return getattr(self, f"{provider}_model", "") or DEFAULT_MODELS.get(provider, "")

    def provider_configured(self, provider: str) -> bool:
        return is_real_key(self.provider_key(provider))

    def configured_providers(self) -> list[str]:
        return [p for p in DEFAULT_MODELS if self.provider_configured(p)]

    def search_configured(self) -> list[str]:
        out = []
        if is_real_key(self.tavily_api_key):
            out.append("tavily")
        if is_real_key(self.brave_api_key):
            out.append("brave")
        if is_real_key(self.google_cse_api_key) and is_real_key(self.google_cse_id):
            out.append("google_cse")
        return out

    def database_is_hosted(self) -> bool:
        return is_real_key(self.database_url) and not self.database_url.startswith("sqlite")

    def password_required(self) -> bool:
        """The UI is locked unless a password is set, or the app is clearly local and key-free."""
        if is_real_key(self.app_password):
            return True
        if self.allow_no_password:
            return False
        return bool(self.configured_providers()) or self.database_is_hosted()

    def safe_dict(self) -> dict:
        """Presence flags only. Safe to display or log."""
        secret_names = {f.name for f in fields(self) if f.name.endswith(("_key", "_password", "_url", "_id")) and f.name not in ("public_api_url",)}
        return {f.name: (bool(getattr(self, f.name)) if f.name in secret_names else getattr(self, f.name)) for f in fields(self)}

    def secret_values(self) -> list[str]:
        return [v for f in fields(self) if f.name.endswith(("_key", "_password", "_url", "_id")) and f.name != "public_api_url"
                for v in [getattr(self, f.name)] if isinstance(v, str) and v]


def _s(name: str, default: str = "") -> str:
    return _get(name, default) or default


def load_geo_settings() -> GeoSettings:
    _dotenv()
    d = DEFAULT_MODELS
    return GeoSettings(
        database_url=_s("DATABASE_URL"),
        app_password=_s("APP_PASSWORD"),
        allow_no_password=_get_bool("ALLOW_NO_PASSWORD", False),
        api_key=_s("GEO_API_KEY"),
        openai_api_key=_s("OPENAI_API_KEY"),
        gemini_api_key=_s("GEMINI_API_KEY"),
        anthropic_api_key=_s("ANTHROPIC_API_KEY"),
        perplexity_api_key=_s("PERPLEXITY_API_KEY"),
        openai_model=_s("GEO_OPENAI_MODEL", _s("OPENAI_MODEL", d["openai"])),
        gemini_model=_s("GEO_GEMINI_MODEL", _s("GEMINI_MODEL", d["gemini"])),
        anthropic_model=_s("GEO_ANTHROPIC_MODEL", _s("ANTHROPIC_MODEL", d["anthropic"])),
        perplexity_model=_s("GEO_PERPLEXITY_MODEL", _s("PERPLEXITY_MODEL", d["perplexity"])),
        anthropic_web_search_tool=_s("ANTHROPIC_WEB_SEARCH_TOOL", "web_search_20250305"),
        use_web_search=_get_bool("GEO_USE_WEB_SEARCH", True),
        tavily_api_key=_s("TAVILY_API_KEY"),
        brave_api_key=_s("BRAVE_API_KEY", _s("SEARCH_API_KEY") if _s("SEARCH_PROVIDER") == "brave" else ""),
        google_cse_api_key=_s("GOOGLE_CSE_API_KEY"),
        google_cse_id=_s("GOOGLE_CSE_ID"),
        discovery_provider=_s("DISCOVERY_PROVIDER", "auto").lower(),
        request_timeout=_get_int("GEO_REQUEST_TIMEOUT", 90),
        max_retries=_get_int("GEO_MAX_RETRIES", 3),
        max_answer_tokens=_get_int("GEO_MAX_ANSWER_TOKENS", 1500),
        api_cors_origins=_s("API_CORS_ORIGINS"),
        public_api_url=_s("PUBLIC_API_URL"),
    )


def get_geo_settings() -> GeoSettings:
    return load_geo_settings()
