"""Perplexity Sonar API (https://docs.perplexity.ai). Search is part of every request."""
from __future__ import annotations

from geo.providers.base import AnswerProvider, Citation, ProviderError, ProviderResponse, dedupe_citations


class PerplexityProvider(AnswerProvider):
    key = "perplexity"
    display_name = "Perplexity"
    supports_web_search = False  # always searches, there is no switch
    endpoint = "https://api.perplexity.ai/chat/completions"
    method_notes = "Perplexity Sonar API. Search is always on. Not identical to the Perplexity consumer app."

    @property
    def collection_method(self) -> str:
        return "perplexity_sonar_search"

    def _request(self, prompt: str) -> ProviderResponse:
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max(self.max_tokens, 256)}
        data = self._post(self.endpoint, {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}, body)
        return self.parse(data)

    def parse(self, data: dict) -> ProviderResponse:
        try:
            text = (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError):
            raise ProviderError("Perplexity: the response had no answer.", "parse") from None
        if not text:
            raise ProviderError("Perplexity: the answer was empty.", "parse")
        cites: list[Citation] = []
        for r in data.get("search_results", []) or []:
            if isinstance(r, dict) and r.get("url"):
                cites.append(Citation(url=r["url"], title=r.get("title", "") or ""))
        if not cites:
            cites = [Citation(url=u) for u in (data.get("citations") or []) if isinstance(u, str) and u]
        u = data.get("usage") or {}
        return ProviderResponse(
            provider=self.key, model=data.get("model") or self.model, text=text, citations=dedupe_citations(cites),
            usage={"input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens"), "total_tokens": u.get("total_tokens")},
            raw_meta={"citations_field_count": len(data.get("citations") or [])},
        )
