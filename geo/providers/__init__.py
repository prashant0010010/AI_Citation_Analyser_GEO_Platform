"""Provider registry. To add a provider, subclass AnswerProvider and add it to REGISTRY."""
from __future__ import annotations

from typing import Optional

from geo.config import GeoSettings, get_geo_settings
from geo.providers.anthropic_provider import AnthropicProvider
from geo.providers.base import AnswerProvider, Citation, ProviderError, ProviderResponse, domain_of  # noqa: F401
from geo.providers.gemini_provider import GeminiProvider
from geo.providers.openai_provider import OpenAIProvider
from geo.providers.perplexity_provider import PerplexityProvider

REGISTRY: dict[str, type[AnswerProvider]] = {
    "openai": OpenAIProvider,
    "gemini": GeminiProvider,
    "anthropic": AnthropicProvider,
    "perplexity": PerplexityProvider,
}


def build_provider(key: str, settings: Optional[GeoSettings] = None, use_web_search: Optional[bool] = None) -> AnswerProvider:
    s = settings or get_geo_settings()
    if key not in REGISTRY:
        raise ProviderError(f"Unknown provider: {key}.", "config")
    if not s.provider_configured(key):
        raise ProviderError(f"{REGISTRY[key].display_name} is not configured. Add its API key in Settings or secrets.", "config")
    return REGISTRY[key](
        s.provider_key(key), s.provider_model(key), timeout=s.request_timeout, max_retries=s.max_retries,
        use_web_search=s.use_web_search if use_web_search is None else use_web_search, max_tokens=s.max_answer_tokens,
        web_search_tool=s.anthropic_web_search_tool,
    )


def provider_statuses(settings: Optional[GeoSettings] = None) -> list[dict]:
    s = settings or get_geo_settings()
    return [{"key": k, "name": cls.display_name, "configured": s.provider_configured(k), "model": s.provider_model(k),
             "web_search": cls.supports_web_search, "notes": cls.method_notes} for k, cls in REGISTRY.items()]
