"""Streamlit startup and page rendering, with and without data."""
import pytest
import responses
from streamlit.testing.v1 import AppTest

from geo import services
from tests.geo.conftest import OPENAI_BODY, ROOT

VIEWS = ["overview", "new_analysis", "monitoring", "projects", "competitors", "trends", "sources", "reports", "automation", "settings"]
CLASSIC = ["home", "new_analysis", "source_collection", "analysis", "results", "citation_opportunities", "report", "methodology", "settings"]


def wrapper(target: str) -> str:
    lines = ["import streamlit as st", "from views import common", "common.inject_css()", "P=[]"]
    lines += [f'P.append(st.Page("views/{v}.py", default={target == "views/" + v + ".py"}))' for v in VIEWS]
    lines += [f'P.append(st.Page("pages/{v}.py", url_path="classic-{v}", visibility="hidden", default={target == "pages/" + v + ".py"}))' for v in CLASSIC]
    lines.append("st.navigation(P).run()")
    return "\n".join(lines)


def run_page(target: str, tmp_path):
    f = ROOT / "_wrap_test.py"
    f.write_text(wrapper(target))
    try:
        return AppTest.from_file(str(f), default_timeout=90).run()
    finally:
        f.unlink()


def test_main_app_starts():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    assert not at.exception


@pytest.mark.parametrize("page", [f"views/{v}.py" for v in VIEWS] + [f"pages/{v}.py" for v in CLASSIC])
def test_every_page_renders_empty(page, tmp_path):
    assert not run_page(page, tmp_path).exception


@responses.activate
@pytest.mark.parametrize("page", [f"views/{v}.py" for v in VIEWS])
def test_every_platform_page_renders_with_data(page, project, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    responses.post("https://api.openai.com/v1/responses", json=OPENAI_BODY)
    services.run_collection(project["id"])
    services.run_collection(project["id"])
    at = run_page(page, tmp_path)
    assert not at.exception, [e.value for e in at.exception]


def test_password_gate(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "correct horse battery")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    assert at.text_input and not at.exception
    at.text_input[0].set_value("wrong")
    at.button[0].click().run()
    assert any("Incorrect password" in e.value for e in at.error)
    at.text_input[0].set_value("correct horse battery")
    at.button[0].click().run()
    assert at.session_state["authed"] is True and not at.exception


def test_locked_when_keys_present_but_no_password(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    assert any("APP_PASSWORD" in m.value for m in at.markdown) or any("no app password" in e.value for e in at.error)
    monkeypatch.setenv("ALLOW_NO_PASSWORD", "true")
    assert not AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run().error
