"""OpenAI Responses API (https://platform.openai.com/docs/api-reference/responses).

With web search enabled the model may search and returns url_citation
annotations. Those annotations are the only citations recorded.
"""
from __future__ import annotations

from geo.providers.base import AnswerProvider, Citation, ProviderError, ProviderResponse, dedupe_citations


class OpenAIProvider(AnswerProvider):
    key = "openai"
    display_name = "OpenAI"
    endpoint = "https://api.openai.com/v1/responses"
    method_notes = ("OpenAI Responses API. With the web_search tool the model decides whether to search; "
                    "this is not identical to the ChatGPT consumer app.")

    @property
    def collection_method(self) -> str:
        return "openai_responses_web_search" if self.use_web_search else "openai_responses_no_search"

    def _request(self, prompt: str) -> ProviderResponse:
        body: dict = {"model": self.model, "input": prompt, "max_output_tokens": max(self.max_tokens, 256)}
        if self.use_web_search:
            body["tools"] = [{"type": "web_search"}]
        data = self._post(self.endpoint, {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}, body)
        return self.parse(data)

    def parse(self, data: dict) -> ProviderResponse:
        if not isinstance(data, dict) or not isinstance(data.get("output"), list):
            raise ProviderError("OpenAI: the response had no output.", "parse")
        if data.get("error"):
            raise ProviderError("OpenAI: the response contained an error.", "server")
        texts, cites, searches = [], [], 0
        for item in data["output"]:
            t = item.get("type")
            if t == "web_search_call":
                searches += 1
            elif t == "message":
                for part in item.get("content", []):
                    if part.get("type") == "output_text":
                        texts.append(part.get("text", ""))
                        for a in part.get("annotations", []) or []:
                            if a.get("type") == "url_citation" and a.get("url"):
                                cites.append(Citation(url=a["url"], title=a.get("title", "") or ""))
        text = "\n".join(x for x in texts if x).strip()
        if not text:
            raise ProviderError("OpenAI: the response contained no answer text.", "parse")
        u = data.get("usage") or {}
        return ProviderResponse(
            provider=self.key, model=data.get("model") or self.model, text=text, citations=dedupe_citations(cites),
            usage={"input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"), "total_tokens": u.get("total_tokens")},
            raw_meta={"web_search_calls": searches, "response_id": data.get("id"), "status": data.get("status")},
        )
