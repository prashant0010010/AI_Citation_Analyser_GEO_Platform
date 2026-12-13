"""Structural validation of the exported n8n workflows. These tests do not need n8n."""
import json
import re
from pathlib import Path

import pytest

N8N_DIR = Path(__file__).resolve().parents[2] / "n8n"
FILES = sorted(N8N_DIR.glob("*.json"))
SECRET_PATTERNS = [r"sk-[A-Za-z0-9]{10,}", r"Bearer\s+[A-Za-z0-9._\-]{20,}", r"\b[A-Fa-f0-9]{32,}\b", r"[A-Za-z0-9+/]{40,}={0,2}"]


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _is_trigger(n):
    return n["type"].endswith("Trigger") or n["type"].endswith("manualTrigger") or n["type"].endswith("webhook")


def test_expected_workflows_exist():
    names = {f.name for f in FILES}
    for n in ("01_collect_ai_answers.json", "02_full_geo_analysis.json", "03_historical_visibility_monitoring.json",
              "04_scheduled_monitoring.json", "05_weekly_report.json", "06_monthly_report.json", "07_generate_pdf_report.json"):
        assert n in names


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_workflow_structure(path):
    wf = json.loads(path.read_text(encoding="utf-8"))
    for key in ("name", "nodes", "connections", "active", "settings"):
        assert key in wf, key
    assert wf["active"] is False
    assert wf["settings"].get("executionOrder") == "v1"
    nodes = wf["nodes"]
    names = [n["name"] for n in nodes]
    ids = [n["id"] for n in nodes]
    assert len(set(names)) == len(names), "duplicate node names"
    assert len(set(ids)) == len(ids), "duplicate node ids"
    for n in nodes:
        for k in ("name", "type", "typeVersion", "position", "parameters", "id"):
            assert k in n, f"{n.get('name')} missing {k}"
        assert len(n["position"]) == 2
    nameset = set(names)
    for src, conns in wf["connections"].items():
        assert src in nameset, f"connection source {src} missing"
        for branch in conns["main"]:
            for link in branch:
                assert link["node"] in nameset, f"connection target {link['node']} missing"
    triggers = [n["name"] for n in nodes if _is_trigger(n)]
    assert triggers, "no trigger node"
    reach, stack = set(triggers), list(triggers)
    while stack:
        cur = stack.pop()
        for branch in wf["connections"].get(cur, {}).get("main", []):
            for link in branch:
                if link["node"] not in reach:
                    reach.add(link["node"])
                    stack.append(link["node"])
    for n in nodes:
        if n["type"].endswith("stickyNote"):
            continue
        assert n["name"] in reach, f"{n['name']} is not reachable from a trigger"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_secrets_and_credentials_are_references(path):
    wf = json.loads(path.read_text(encoding="utf-8"))
    for s in _strings(wf):
        # expressions and URLs are not secrets; check everything else
        for pat in SECRET_PATTERNS:
            assert not re.search(pat, s), f"possible secret matching {pat}: {s[:40]}"
    for n in wf["nodes"]:
        if n["type"].endswith("httpRequest"):
            p = n["parameters"]
            assert p["authentication"] == "genericCredentialType" and p["genericAuthType"] == "httpHeaderAuth"
            assert n["credentials"]["httpHeaderAuth"]["id"] == ""
            assert n["credentials"]["httpHeaderAuth"]["name"] == "GEO API Key"
            assert "headerParameters" not in p, "do not put auth headers in parameters"
        for cred in n.get("credentials", {}).values():
            assert cred.get("id") == ""


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_urls_use_config_and_config_has_placeholders(path):
    wf = json.loads(path.read_text(encoding="utf-8"))
    by_name = {n["name"]: n for n in wf["nodes"]}
    assert "Config" in by_name and by_name["Config"]["type"] == "n8n-nodes-base.set"
    cfg = {a["name"]: a["value"] for a in by_name["Config"]["parameters"]["assignments"]["assignments"]}
    assert cfg["api_base_url"] == "https://YOUR-API-SERVICE.onrender.com"
    assert "project_id" in cfg
    http = [n for n in wf["nodes"] if n["type"].endswith("httpRequest")]
    assert http
    for n in http:
        assert "$('Config').first().json.api_base_url" in n["parameters"]["url"], n["name"]
        assert n["parameters"]["url"].startswith("={{")


def test_loops_have_a_max_attempt_guard():
    for f in FILES:
        text = f.read_text(encoding="utf-8")
        if "Wait Before Poll" in text:
            assert "max_poll_attempts" in text and "$runIndex" in text


def test_report_workflows_email_is_disabled_and_labelled():
    for f in ("05_weekly_report.json", "06_monthly_report.json"):
        wf = json.loads((N8N_DIR / f).read_text(encoding="utf-8"))
        em = [n for n in wf["nodes"] if n["type"].endswith("emailSend")]
        assert len(em) == 1 and em[0].get("disabled") is True
        assert "OPTIONAL" in em[0]["name"] and "untested" in em[0]["name"]


def test_no_em_dashes_or_arrows():
    for f in FILES:
        t = f.read_text(encoding="utf-8")
        assert "—" not in t and "→" not in t
