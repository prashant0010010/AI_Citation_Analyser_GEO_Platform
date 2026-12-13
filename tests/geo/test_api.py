import pytest
import responses
from fastapi.testclient import TestClient

from geo.db import repo
from tests.geo.conftest import OPENAI_BODY

KEY = "test-api-key-0123456789abcdef"
H = {"Authorization": f"Bearer {KEY}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GEO_API_KEY", KEY)
    import api.main as am
    am._hits.clear(); am._fail.clear()
    with TestClient(am.create_app()) as c:
        yield c


def test_health_is_public_and_leaks_nothing(client):
    r = client.get("/health").json()
    assert r["status"] == "ok" and r["api_enabled"] is True and KEY not in str(r)


@pytest.mark.parametrize("path", ["/v1/projects", "/v1/providers", "/v1/runs/1", "/v1/reports/1/download"])
def test_endpoints_require_authentication(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get(path, headers={"X-API-Key": KEY}).status_code != 401


def test_api_disabled_without_key(monkeypatch):
    monkeypatch.delenv("GEO_API_KEY", raising=False)
    import api.main as am
    with TestClient(am.create_app()) as c:
        assert c.get("/v1/projects", headers=H).status_code == 503


def test_brute_force_lockout(client):
    for _ in range(10):
        client.get("/v1/projects", headers={"Authorization": "Bearer nope"})
    assert client.get("/v1/projects", headers=H).status_code == 429


def test_list_and_get_project_and_404(client, project):
    assert client.get("/v1/projects", headers=H).json()["projects"][0]["brand"] == "Lumen Ledger"
    p = client.get(f"/v1/projects/{project['id']}", headers=H).json()
    assert len(p["prompts"]) == 2 and len(p["competitors"]) == 2
    r = client.get("/v1/projects/999", headers=H)
    assert r.status_code == 404 and "request_id" in r.json()


def test_input_validation(client, project):
    pid = project["id"]
    assert client.post(f"/v1/projects/{pid}/collect", headers=H, json={"bogus": 1}).status_code == 422
    assert client.post(f"/v1/projects/{pid}/collect", headers=H, json={"providers": "openai"}).status_code == 422
    assert client.post(f"/v1/projects/{pid}/reports", headers=H, json={"kind": "yearly"}).status_code == 422
    assert client.post(f"/v1/projects/{pid}/analyze", headers=H, json={"providers": ["nope"]}).status_code == 422
    assert client.post(f"/v1/projects/{pid}/sources/discover", headers=H, json={"query": "x"}).status_code == 422
    assert client.get(f"/v1/projects/{pid}/history?scope=bad", headers=H).status_code == 422


def test_collect_without_provider_keys_is_clear_409(client, project):
    r = client.post(f"/v1/projects/{project['id']}/collect", headers=H, json={})
    assert r.status_code == 409 and "No API key" in r.json()["error"]


@responses.activate
def test_collect_wait_metrics_history_report_download(client, project, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    responses.add_passthru("http://testserver")
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    pid = project["id"]
    r = client.post(f"/v1/projects/{pid}/collect", headers=H, json={"wait": True})
    assert r.status_code == 200 and r.json()["status"] == "completed" and r.json()["done"] is True
    run_id = r.json()["run_id"]
    assert client.get(f"/v1/runs/{run_id}", headers=H).json()["summary"]["answers_ok"] == 2
    m = client.get(f"/v1/projects/{pid}/metrics", headers=H).json()
    assert m["metrics"]["mention_rate"] == 100.0 and m["findings"]
    h = client.get(f"/v1/projects/{pid}/history?metric=mention_rate", headers=H).json()["observations"]
    assert h and h[0]["metric"] == "mention_rate"
    rep = client.post(f"/v1/projects/{pid}/reports", headers=H, json={"kind": "weekly"})
    assert rep.status_code == 201
    dl = client.get(rep.json()["download"], headers=H)
    assert dl.status_code == 200 and dl.content[:4] == b"%PDF" and dl.headers["content-type"] == "application/pdf"
    assert len(client.get(f"/v1/projects/{pid}/reports", headers=H).json()["reports"]) == 1


@responses.activate
def test_async_collect_returns_run_id_and_blocks_duplicates(client, project, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    responses.add_passthru("http://testserver")
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    pid = project["id"]
    rid = repo.create_run(pid, "collection", "api")  # simulate a run in progress
    dup = client.post(f"/v1/projects/{pid}/collect", headers=H, json={})
    assert dup.status_code == 409 and dup.json()["run_id"] == rid
    repo.finish_run(rid, "completed")
    r = client.post(f"/v1/projects/{pid}/collect", headers=H, json={})
    assert r.status_code == 202 and r.json()["status"] == "running"
    import time
    for _ in range(50):  # wait for the background task so the HTTP mock is still active while it runs
        done = client.get(f"/v1/runs/{r.json()['run_id']}", headers=H).json()
        if done["done"]:
            break
        time.sleep(0.1)
    assert done["status"] == "completed" and done["summary"]["answers_ok"] == 2


def test_metrics_before_any_run_is_404_and_report_409(client, project):
    assert client.get(f"/v1/projects/{project['id']}/metrics", headers=H).status_code == 404
    assert client.post(f"/v1/projects/{project['id']}/reports", headers=H, json={"kind": "weekly"}).status_code == 409


@responses.activate
def test_discover_endpoint_and_missing_search_key(client, project, monkeypatch):
    pid = project["id"]
    assert client.post(f"/v1/projects/{pid}/sources/discover", headers=H, json={"query": "best crm"}).status_code == 409
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key-123")
    responses.add_passthru("http://testserver")
    responses.post("https://api.tavily.com/search", json={"results": [{"title": "T", "url": "https://x.example/a", "content": "c"}]})
    r = client.post(f"/v1/projects/{pid}/sources/discover", headers=H, json={"query": "best crm"}).json()
    assert r["origin"] == "search_discovered" and r["stored_new"] == 1


def test_errors_never_leak_secrets(client, project, monkeypatch):
    r = client.get("/v1/projects/abc", headers=H)
    assert r.status_code == 422 and KEY not in r.text
