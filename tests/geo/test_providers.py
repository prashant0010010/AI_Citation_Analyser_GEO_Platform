import pytest
import responses

from geo.config import load_geo_settings
from geo.providers import REGISTRY, build_provider, provider_statuses
from geo.providers.base import ProviderError, domain_of
from tests.geo.conftest import OPENAI_BODY


def mk(key, **kw):
    return REGISTRY[key]("secret-key-123456", "model-x", timeout=5, max_retries=kw.pop("retries", 2), **kw)


@responses.activate
def test_openai_parses_answer_citations_usage():
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    r = mk("openai").ask("best accounting software")
    assert "Lumen Ledger" in r.text and [c.url for c in r.citations] == ["https://lumenledger.example/pricing", "https://reviews.example/a"]
    assert r.usage["total_tokens"] == 60 and r.raw_meta["web_search_calls"] == 1
    assert r.provider == "openai" and r.collection_method == "openai_responses_web_search" and r.collected_at.tzinfo
    body = responses.calls[0].request.body
    assert b'"web_search"' in body and b"secret-key" not in body


@responses.activate
def test_openai_without_search_has_no_tool_and_no_invented_citations():
    body = {**OPENAI_BODY, "output": [{"type": "message", "content": [{"type": "output_text", "text": "Plain answer.", "annotations": []}]}]}
    responses.post("https://api.openai.com/v1/responses", json=body)
    r = mk("openai", use_web_search=False).ask("q")
    assert r.citations == [] and r.collection_method == "openai_responses_no_search" and b"tools" not in responses.calls[0].request.body


@responses.activate
def test_gemini_grounding_uses_chunk_title_as_domain():
    data = {"candidates": [{"content": {"parts": [{"text": "Answer about Lumen Ledger."}]}, "finishReason": "STOP",
                            "groundingMetadata": {"webSearchQueries": ["q"], "groundingChunks": [
                                {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc", "title": "example.com"}}]}}],
            "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 9, "totalTokenCount": 13}}
    responses.post("https://generativelanguage.googleapis.com/v1beta/models/model-x:generateContent", json=data)
    r = mk("gemini").ask("q")
    assert domain_of(r.citations[0].url, r.citations[0].domain_hint) == "example.com"
    assert r.usage["total_tokens"] == 13 and r.raw_meta["web_search_queries"] == ["q"]
    assert responses.calls[0].request.headers["x-goog-api-key"] == "secret-key-123456"
    assert "secret-key" not in responses.calls[0].request.url


@responses.activate
def test_anthropic_only_text_citations_count_not_retrieved_results():
    data = {"model": "claude-x", "stop_reason": "end_turn", "usage": {"input_tokens": 5, "output_tokens": 7, "server_tool_use": {"web_search_requests": 1}},
            "content": [{"type": "server_tool_use", "name": "web_search", "input": {"query": "q"}},
                        {"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": "https://retrieved.example/x", "title": "R"}]},
                        {"type": "text", "text": "Lumen Ledger is great.", "citations": [{"type": "web_search_result_location", "url": "https://cited.example/y", "title": "C", "cited_text": "t"}]}]}
    responses.post("https://api.anthropic.com/v1/messages", json=data)
    r = mk("anthropic").ask("q")
    assert [c.url for c in r.citations] == ["https://cited.example/y"]
    assert r.raw_meta["search_results_retrieved"][0]["url"] == "https://retrieved.example/x" and r.usage["web_search_requests"] == 1


@responses.activate
def test_anthropic_pause_turn_continues():
    first = {"stop_reason": "pause_turn", "usage": {"input_tokens": 1, "output_tokens": 1}, "content": [{"type": "server_tool_use", "name": "web_search", "input": {"query": "q"}}]}
    second = {"stop_reason": "end_turn", "usage": {"input_tokens": 2, "output_tokens": 2}, "content": [{"type": "text", "text": "Done."}]}
    responses.post("https://api.anthropic.com/v1/messages", json=first)
    responses.post("https://api.anthropic.com/v1/messages", json=second)
    r = mk("anthropic").ask("q")
    assert r.text == "Done." and r.usage["input_tokens"] == 3 and len(responses.calls) == 2


@responses.activate
def test_perplexity_search_results_become_citations():
    data = {"model": "sonar", "choices": [{"message": {"content": "Lumen Ledger leads [1]."}}], "citations": ["https://a.example/1"],
            "search_results": [{"title": "A", "url": "https://a.example/1"}], "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}}
    responses.post("https://api.perplexity.ai/chat/completions", json=data)
    r = mk("perplexity").ask("q")
    assert r.citations[0].title == "A" and r.usage["input_tokens"] == 3 and r.collection_method == "perplexity_sonar_search"


@responses.activate
def test_perplexity_falls_back_to_citation_urls_only_when_supplied():
    responses.post("https://api.perplexity.ai/chat/completions", json={"choices": [{"message": {"content": "x"}}], "citations": ["https://b.example"]})
    assert mk("perplexity").ask("q").citations[0].url == "https://b.example"
    responses.replace(responses.POST, "https://api.perplexity.ai/chat/completions", json={"choices": [{"message": {"content": "x"}}]})
    assert mk("perplexity").ask("q").citations == []


@responses.activate
def test_rate_limit_retries_then_succeeds():
    responses.post("https://api.openai.com/v1/responses", status=429, headers={"retry-after": "1"}, json={"error": {"message": "slow down"}})
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    assert mk("openai").ask("q").text and len(responses.calls) == 2


@responses.activate
def test_rate_limit_gives_up_after_retries_with_safe_message():
    responses.post("https://api.openai.com/v1/responses", status=429, json={"error": {"message": "quota for key secret-key-123456"}})
    with pytest.raises(ProviderError) as e:
        mk("openai", retries=1).ask("q")
    assert e.value.kind == "rate_limit" and "secret-key-123456" not in str(e.value) and len(responses.calls) == 2


@responses.activate
@pytest.mark.parametrize("status,kind", [(401, "auth"), (403, "auth"), (400, "bad_request"), (404, "bad_request")])
def test_non_retryable_errors(status, kind):
    responses.post("https://api.openai.com/v1/responses", status=status, json={"error": {"message": "nope"}})
    with pytest.raises(ProviderError) as e:
        mk("openai").ask("q")
    assert e.value.kind == kind and len(responses.calls) == 1


@responses.activate
def test_server_error_retries_and_malformed_json_is_parse_error():
    responses.post("https://api.openai.com/v1/responses", status=503)
    with pytest.raises(ProviderError) as e:
        mk("openai", retries=2).ask("q")
    assert e.value.kind == "server" and len(responses.calls) == 3
    responses.reset()
    responses.post("https://api.openai.com/v1/responses", body="not json")
    with pytest.raises(ProviderError) as e2:
        mk("openai").ask("q")
    assert e2.value.kind == "parse"


@responses.activate
def test_timeout_and_empty_answers():
    import requests
    responses.post("https://api.openai.com/v1/responses", body=requests.exceptions.Timeout())
    with pytest.raises(ProviderError) as e:
        mk("openai", retries=0).ask("q")
    assert e.value.kind == "timeout"
    responses.reset()
    responses.post("https://api.openai.com/v1/responses", json={"output": [{"type": "message", "content": [{"type": "output_text", "text": ""}]}]})
    with pytest.raises(ProviderError):
        mk("openai").ask("q")
    with pytest.raises(ProviderError):
        mk("openai").ask("   ")


def test_missing_credentials_do_not_break(monkeypatch):
    s = load_geo_settings()
    assert s.configured_providers() == [] and all(not p["configured"] for p in provider_statuses(s))
    with pytest.raises(ProviderError) as e:
        build_provider("openai", s)
    assert e.value.kind == "config"
    monkeypatch.setenv("OPENAI_API_KEY", "YOUR_API_KEY_HERE")
    assert load_geo_settings().configured_providers() == []
    monkeypatch.setenv("OPENAI_API_KEY", "sk-real-looking-key")
    assert load_geo_settings().configured_providers() == ["openai"]


def test_safe_dict_never_contains_secret_values(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-super-secret-value")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:pw-secret@h/db")
    s = load_geo_settings()
    assert "super-secret" not in str(s.safe_dict()) and "pw-secret" not in str(s.safe_dict())
