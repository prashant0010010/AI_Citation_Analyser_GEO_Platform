"""Google Gemini generateContent API with optional Grounding with Google Search.

Grounding sources come from groundingMetadata.groundingChunks. Their URIs are
Google redirect links; the chunk title is the source domain, which is what the
analytics use. The answer text is not changed.
"""
from __future__ import annotations

from geo.providers.base import AnswerProvider, Citation, ProviderError, ProviderResponse, dedupe_citations


class GeminiProvider(AnswerProvider):
    key = "gemini"
    display_name = "Google Gemini"
    method_notes = ("Gemini API with Grounding with Google Search. Grounded source links are Google redirect URLs; "
                    "the source domain is taken from the chunk title. Not identical to the Gemini consumer app or Google AI Mode.")

    @property
    def collection_method(self) -> str:
        return "gemini_generate_content_grounded" if self.use_web_search else "gemini_generate_content_no_search"

    def _request(self, prompt: str) -> ProviderResponse:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body: dict = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                      "generationConfig": {"maxOutputTokens": max(self.max_tokens, 256)}}
        if self.use_web_search:
            body["tools"] = [{"google_search": {}}]
        data = self._post(url, {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}, body)
        return self.parse(data)

    def parse(self, data: dict) -> ProviderResponse:
        cands = data.get("candidates") if isinstance(data, dict) else None
        if not cands:
            fb = (data or {}).get("promptFeedback", {}).get("blockReason") if isinstance(data, dict) else None
            raise ProviderError(f"Gemini: no answer was returned{' (blocked: ' + str(fb) + ')' if fb else ''}.", "parse")
        cand = cands[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
        if not text:
            raise ProviderError(f"Gemini: the answer was empty (finish reason: {cand.get('finishReason', 'unknown')}).", "parse")
        gm = cand.get("groundingMetadata") or {}
        cites = []
        for ch in gm.get("groundingChunks", []) or []:
            web = ch.get("web") or {}
            if web.get("uri"):
                title = web.get("title", "") or ""
                cites.append(Citation(url=web["uri"], title=title, domain_hint=title))
        um = data.get("usageMetadata") or {}
        return ProviderResponse(
            provider=self.key, model=data.get("modelVersion") or self.model, text=text, citations=dedupe_citations(cites),
            usage={"input_tokens": um.get("promptTokenCount"), "output_tokens": um.get("candidatesTokenCount"), "total_tokens": um.get("totalTokenCount")},
            raw_meta={"web_search_queries": gm.get("webSearchQueries", []), "finish_reason": cand.get("finishReason")},
        )
