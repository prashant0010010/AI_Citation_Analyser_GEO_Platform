import json
from pathlib import Path

import pytest
import responses
from sqlalchemy import inspect

from geo import services
from geo.config import load_geo_settings
from geo.db import repo
from geo.db.session import DatabaseError, database_info, get_engine, init_db, normalise_url, resolve_url
from geo.validation import ValidationError, validate_competitor, validate_project, validate_prompt
from tests.geo.conftest import OPENAI_BODY

DATA = Path(__file__).resolve().parents[2] / "data"


def test_schema_is_created_automatically_with_all_tables():
    eng = init_db()
    tables = set(inspect(eng).get_table_names())
    assert {"projects", "competitors", "prompts", "ai_providers", "ai_answers", "brand_mentions", "citations", "analysis_runs", "observations",
            "reports", "discovered_sources", "analysis_results", "schema_info"} <= tables
    assert database_info()["schema_version"] == 1 and database_info()["persistent"] is False
    init_db()  # idempotent


def test_url_normalisation_and_bad_url_is_safe():
    assert normalise_url("postgres://u:p@h:5432/db") == "postgresql+psycopg2://u:p@h:5432/db"
    assert normalise_url("postgresql://u:p@h/db").startswith("postgresql+psycopg2://")
    assert resolve_url("") .startswith("sqlite") and resolve_url("YOUR_API_KEY_HERE").startswith("sqlite")
    with pytest.raises(DatabaseError) as e:
        get_engine("notadb://user:topsecret@host/db")
    assert "topsecret" not in str(e.value)


def test_data_persists_across_engine_instances(tmp_path):
    p = repo.create_project(validate_project({"name": "P", "brand": "B"}))
    from geo.db import session as s
    s._engines.clear(); s._initialised.clear()  # simulate a restart: new engine on the same file
    assert repo.get_project(p["id"])["brand"] == "B"


def test_project_crud_and_validation(project):
    assert [c["name"] for c in project["competitors"]] == ["Ledgerly", "Tallyworks"] and project["aliases"] == ["LumenLedger"]
    assert project["website"] == "https://lumenledger.example/"
    repo.update_project(project["id"], validate_project({"brand": "Lumen"}, partial=True))
    assert repo.get_project(project["id"])["brand"] == "Lumen"
    with pytest.raises(ValidationError):
        repo.add_prompt(project["id"], "best accounting software for small businesses")  # duplicate
    with pytest.raises(ValidationError):
        repo.add_competitor(project["id"], validate_competitor({"name": "Ledgerly"}))
    repo.update_prompt(project["prompts"][0]["id"], active=False)
    assert not repo.get_project(project["id"])["prompts"][0]["active"]
    repo.delete_competitor(project["competitors"][0]["id"])
    repo.delete_prompt(project["prompts"][1]["id"])
    p = repo.get_project(project["id"])
    assert len(p["competitors"]) == 1 and len(p["prompts"]) == 1
    repo.delete_project(project["id"])
    assert repo.get_project(project["id"]) is None and repo.counts()["projects"] == 0


@pytest.mark.parametrize("data,msg", [({"name": "", "brand": "B"}, "Project name"), ({"name": "x" * 200, "brand": "B"}, "at most"),
                                      ({"name": "N", "brand": ""}, "brand"), ({"name": "N", "brand": "B", "website": "not a url"}, "website"),
                                      ({"name": "N", "brand": "B", "providers": ["nope"]}, "Unknown provider")])
def test_invalid_project_input(data, msg):
    with pytest.raises(ValidationError, match=msg):
        validate_project(data, ["openai"])


def test_invalid_competitor_and_prompt():
    with pytest.raises(ValidationError):
        validate_competitor({"name": "X", "domain": "nodot"})
    with pytest.raises(ValidationError):
        validate_prompt("   ")
    assert validate_prompt("a\x00b") == "ab"


@responses.activate
def test_collection_persists_answers_mentions_citations_and_history(project, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    res = services.run_collection(project["id"])
    assert res["status"] == "completed" and res["summary"]["answers_ok"] == 2
    ans = repo.answers_for_runs([res["run_id"]])
    a = ans[0]
    assert a["provider"] == "openai" and a["model"] == "gpt-4o-mini" and a["collection_method"] == "openai_responses_web_search" and a["collected_at"]
    assert {m["subject_name"] for m in a["mentions"]} == {"Lumen Ledger", "Ledgerly", "Tallyworks"}
    own = [c for c in a["citations"] if c["is_target"]]
    assert len(own) == 1 and own[0]["origin"] == "ai_provider"
    tgt = next(m for m in a["mentions"] if m["subject_type"] == "target")
    assert tgt["mention_type"] == "recommended" and tgt["reason"] and tgt["evidence"]
    assert repo.observations(project["id"], "project", "mention_rate")[0]["value"] == 100.0
    # second run builds history and compares
    services.run_collection(project["id"])
    assert len(repo.observations(project["id"], "project", "mention_rate")) == 2
    snap = services.snapshot(project["id"])
    assert snap["previous"] is not None and snap["findings"]


@responses.activate
def test_partial_failure_and_auth_failure_do_not_stop_other_providers(project, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    monkeypatch.setenv("PERPLEXITY_API_KEY", "pplx-test-key-123456")
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    responses.post("https://api.perplexity.ai/chat/completions", status=401, json={"error": {"message": "bad key"}})
    res = services.run_collection(project["id"])
    assert res["status"] == "partial"
    ans = repo.answers_for_runs([res["run_id"]], False)
    assert sum(a["status"] == "error" for a in ans) == 2 and any("Skipped" in a["error"] for a in ans)
    assert len([c for c in responses.calls if "perplexity" in c.request.url]) == 1  # no wasted calls after auth failure
    assert services.snapshot(project["id"])["metrics"]["answers_failed"] == 2


@responses.activate
def test_all_failed_marks_run_failed(project, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    responses.post("https://api.openai.com/v1/responses", status=500)
    res = services.run_collection(project["id"])
    assert res["status"] == "failed" and repo.get_run(res["run_id"])["error"]


def test_collection_without_credentials_or_prompts_gives_clear_errors(project, monkeypatch):
    with pytest.raises(services.ServiceError, match="No API key"):
        services.run_collection(project["id"])
    for p in project["prompts"]:
        repo.update_prompt(p["id"], active=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    with pytest.raises(services.ServiceError, match="no active prompts"):
        services.run_collection(project["id"])
    with pytest.raises(services.ServiceError):
        services.run_collection(999)


@responses.activate
def test_mention_override_updates_metrics(project, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    res = services.run_collection(project["id"])
    a = repo.answers_for_runs([res["run_id"]])[0]
    mid = next(m["id"] for m in a["mentions"] if m["subject_type"] == "target")
    repo.set_mention_override(mid, "mentioned")
    services._store_observations(project["id"], res["run_id"])
    assert services.snapshot(project["id"])["metrics"]["recommendation_rate"] == 50.0
    with pytest.raises(ValidationError):
        repo.set_mention_override(mid, "bogus")


@responses.activate
def test_full_analysis_uses_original_engine_with_collected_answers(project, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    services.run_collection(project["id"])
    html = (DATA / "sample_article.html").read_text(encoding="utf-8")
    res = services.run_full_analysis(project["id"], target_pasted=html)
    assert res["status"] == "completed" and res["summary"]["cqs"] is not None and res["summary"]["answers_used"] == 2
    rec = repo.list_analysis_results(project["id"])[0]
    assert len(rec["metrics"]) == 16 and set(rec["pillars"]) and rec["cqs"] == res["summary"]["cqs"]
    assert any(r["kind"] == "classic_analysis" for r in repo.list_reports(project["id"]))


def test_full_analysis_reports_unreadable_target(project):
    with pytest.raises(services.ServiceError):
        services.run_full_analysis(project["id"], target_pasted="too short")
    assert repo.list_runs(project["id"], "full_analysis")[0]["status"] == "failed"


@responses.activate
def test_reports_generate_store_and_validate(project, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    with pytest.raises(services.ServiceError, match="No collected answers"):
        services.generate_report(project["id"], "on_demand")
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    services.run_collection(project["id"])
    services.run_collection(project["id"])
    for kind in ("on_demand", "weekly", "monthly"):
        rec = services.generate_report(project["id"], kind)
        pdf = repo.get_report(rec["id"])["pdf"]
        assert pdf[:4] == b"%PDF" and rec["size_bytes"] == len(pdf)
    from pypdf import PdfReader
    import io
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
    for needle in ("Key findings", "AI provider comparison", "Competitor comparison", "Cited domains", "Historical changes", "Methodology"):
        assert needle in text
    assert len(repo.list_reports(project["id"])) == 3


def test_stale_runs_are_failed(project):
    rid = repo.create_run(project["id"], "collection")
    assert repo.running_run(project["id"], "collection")["id"] == rid
    assert repo.fail_stale_runs(0) == 1 and repo.get_run(rid)["status"] == "failed"


@responses.activate
def test_discovery_providers_mocked(monkeypatch):
    from geo import discovery
    with pytest.raises(discovery.DiscoveryError, match="No search provider"):
        discovery.discover("q")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key-123")
    responses.post("https://api.tavily.com/search", json={"results": [{"title": "T", "url": "https://x.example/a", "content": "c", "score": 0.9},
                                                                       {"title": "bad", "url": "javascript:alert(1)"}]})
    hits = discovery.discover("best crm")
    assert len(hits) == 1 and hits[0].provider == "tavily" and hits[0].domain == "x.example"
    assert responses.calls[0].request.headers["Authorization"] == "Bearer tvly-test-key-123"
    monkeypatch.setenv("BRAVE_API_KEY", "brave-test-key-123")
    responses.get("https://api.search.brave.com/res/v1/web/search", json={"web": {"results": [{"title": "B", "url": "https://b.example", "description": "d"}]}})
    assert discovery.discover("q", "brave")[0].url == "https://b.example"
    responses.replace(responses.POST, "https://api.tavily.com/search", status=429)
    with pytest.raises(discovery.DiscoveryError, match="rate limit"):
        discovery.discover("q", "tavily")


@responses.activate
def test_sources_are_kept_apart_by_origin(project):
    repo.save_sources(project["id"], "search_discovered", "tavily", "q", [{"url": "https://a.example", "title": "A", "domain": "a.example"}])
    repo.save_sources(project["id"], "user_provided", "", "", [{"url": "https://a.example", "title": "A", "domain": "a.example"}])
    assert len(repo.list_sources(project["id"])) == 2 and len(repo.list_sources(project["id"], "user_provided")) == 1
    assert repo.save_sources(project["id"], "user_provided", "", "", [{"url": "https://a.example", "title": "A", "domain": "a.example"}]) == 0


@responses.activate
def test_robots_txt_is_respected():
    from geo.discovery import allowed_by_robots
    responses.get("https://blocked.example/robots.txt", body="User-agent: *\nDisallow: /private")
    assert not allowed_by_robots("https://blocked.example/private/x") and allowed_by_robots("https://blocked.example/open")
    responses.get("https://none.example/robots.txt", status=404)
    assert allowed_by_robots("https://none.example/x")
