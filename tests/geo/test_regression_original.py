"""The original analyser must be untouched and still produce the same scores."""
import hashlib
import json
from pathlib import Path

from collectors.source_collector import collect_all
from core.demo import load_demo
from core.pipeline import analyse
from models.schemas import AnalysisSession

ROOT = Path(__file__).resolve().parents[2]
GOLD = json.loads((Path(__file__).parent / "golden_original.json").read_text())
CHANGED_ON_PURPOSE = {"app.py"}


def test_original_python_files_are_byte_identical():
    bad = []
    for rel, digest in GOLD["files"].items():
        if rel in CHANGED_ON_PURPOSE:
            continue
        f = ROOT / rel
        if not f.exists() or hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            bad.append(rel)
    assert not bad, f"Original modules changed: {bad}"


def test_original_app_preserved_as_classic_app():
    original = (ROOT / "classic_app.py").read_text()
    assert "pages/home.py" in original and "st.navigation(pages)" in original


def test_cqs_pillars_and_all_16_metrics_unchanged():
    s = AnalysisSession()
    load_demo(s)
    collect_all(s)
    r = analyse(s)
    assert r.scoring["overall"] == GOLD["overall"] and r.scoring["band"] == GOLD["band"]
    assert {k: v["score"] for k, v in r.scoring["pillars"].items()} == GOLD["pillars"]
    assert len(r.metrics) == 16
    for m in r.metrics:
        name, score, status = GOLD["metrics"][str(m.id)]
        assert (m.name, m.score, m.status) == (name, score, status)


def test_original_pdf_still_builds():
    from reporting.pdf_report import build_pdf

    s = AnalysisSession()
    load_demo(s)
    collect_all(s)
    analyse(s)
    assert build_pdf(s)[:4] == b"%PDF"


def test_original_manual_workflow_needs_no_keys_or_database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    s = AnalysisSession()
    load_demo(s)
    collect_all(s)
    assert analyse(s).scoring["overall"] is not None
