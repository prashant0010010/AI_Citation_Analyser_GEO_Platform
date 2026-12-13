"""Anthropic Messages API with the optional server-side web search tool.

Only citations attached to the answer text (web_search_result_location) are
recorded as citations. Pages the tool merely retrieved are kept in raw_meta as
search results and are not claimed to be citations.
"""
from __future__ import annotations

from geo.providers.base import AnswerProvider, Citation, ProviderError, ProviderResponse, dedupe_citations


class AnthropicProvider(AnswerProvider):
    key = "anthropic"
    display_name = "Anthropic Claude"
    endpoint = "https://api.anthropic.com/v1/messages"
    method_notes = ("Claude Messages API with the server-side web search tool. Not identical to the Claude consumer app. "
                    "Web search must be enabled for your organisation in the Anthropic Console.")
    max_continuations = 2

    @property
    def collection_method(self) -> str:
        return "anthropic_messages_web_search" if self.use_web_search else "anthropic_messages_no_search"

    def _headers(self) -> dict:
        return {"x-api-key": self._api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}

    def _request(self, prompt: str) -> ProviderResponse:
        tool = self.options.get("web_search_tool") or "web_search_20250305"
        messages: list[dict] = [{"role": "user", "content": prompt}]
        content_all: list[dict] = []
        usage_total = {"input_tokens": 0, "output_tokens": 0}
        searches, data = 0, {}
        for _ in range(self.max_continuations + 1):
            body: dict = {"model": self.model, "max_tokens": max(self.max_tokens, 256), "messages": messages}
            if self.use_web_search:
                body["tools"] = [{"type": tool, "name": "web_search", "max_uses": 3}]
            data = self._post(self.endpoint, self._headers(), body)
            blocks = data.get("content") if isinstance(data, dict) else None
            if not isinstance(blocks, list):
                raise ProviderError("Anthropic: the response had no content.", "parse")
            content_all.extend(blocks)
            u = data.get("usage") or {}
            usage_total["input_tokens"] += u.get("input_tokens") or 0
            usage_total["output_tokens"] += u.get("output_tokens") or 0
            searches += ((u.get("server_tool_use") or {}).get("web_search_requests")) or 0
            if data.get("stop_reason") != "pause_turn":
                break
            messages = [*messages, {"role": "assistant", "content": blocks}]
        return self.parse({**data, "content": content_all, "_usage": usage_total, "_searches": searches})

    def parse(self, data: dict) -> ProviderResponse:
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError("Anthropic: the response had no content.", "parse")
        texts, cites, results, queries, errors = [], [], [], [], []
        for b in blocks:
            t = b.get("type")
            if t == "text":
                texts.append(b.get("text", ""))
                for c in b.get("citations", []) or []:
                    if c.get("type") == "web_search_result_location" and c.get("url"):
                        cites.append(Citation(url=c["url"], title=c.get("title", "") or "", cited_text=(c.get("cited_text") or "")[:300]))
            elif t == "server_tool_use" and b.get("name") == "web_search":
                queries.append((b.get("input") or {}).get("query", ""))
            elif t == "web_search_tool_result":
                content = b.get("content")
                if isinstance(content, list):
                    results.extend({"url": r.get("url", ""), "title": r.get("title", "")} for r in content if isinstance(r, dict))
                elif isinstance(content, dict) and content.get("type") == "web_search_tool_result_error":
                    errors.append(content.get("error_code", "error"))
        text = "".join(texts).strip()
        if not text:
            raise ProviderError("Anthropic: the response contained no answer text.", "parse")
        u = data.get("_usage") or data.get("usage") or {}
        return ProviderResponse(
            provider=self.key, model=data.get("model") or self.model, text=text, citations=dedupe_citations(cites),
            usage={"input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                   "total_tokens": (u.get("input_tokens") or 0) + (u.get("output_tokens") or 0),
                   "web_search_requests": data.get("_searches", 0)},
            raw_meta={"search_queries": queries, "search_results_retrieved": results[:20], "search_errors": errors, "stop_reason": data.get("stop_reason")},
        )
