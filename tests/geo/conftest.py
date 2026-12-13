import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

PROVIDER_ENV = ["OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "PERPLEXITY_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY",
                "GOOGLE_CSE_API_KEY", "GOOGLE_CSE_ID", "APP_PASSWORD", "GEO_API_KEY", "ALLOW_NO_PASSWORD", "SEARCH_PROVIDER", "SEARCH_API_KEY"]


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Every test gets its own empty SQLite database and no provider keys."""
    for k in PROVIDER_ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setattr("geo.providers.base._sleep", lambda s: None)
    from config.settings import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()  # never leak a cached Settings (with test keys) into the original tests


@pytest.fixture
def project():
    from geo.db import repo
    from geo.validation import validate_competitor, validate_project

    p = repo.create_project(validate_project({"name": "Demo", "brand": "Lumen Ledger", "website": "lumenledger.example", "aliases": "LumenLedger",
                                              "industry": "Accounting", "country": "New Zealand"}))
    repo.add_competitor(p["id"], validate_competitor({"name": "Ledgerly", "domain": "ledgerly.example"}))
    repo.add_competitor(p["id"], validate_competitor({"name": "Tallyworks", "domain": "tallyworks.example"}))
    repo.add_prompt(p["id"], "best accounting software for small businesses")
    repo.add_prompt(p["id"], "accounting tools for freelancers in New Zealand")
    return repo.get_project(p["id"])


OPENAI_BODY = {"id": "resp_1", "model": "gpt-4o-mini", "status": "completed", "usage": {"input_tokens": 10, "output_tokens": 50, "total_tokens": 60},
               "output": [{"type": "web_search_call"}, {"type": "message", "content": [{"type": "output_text",
               "text": "Top picks for small businesses:\n1. Lumen Ledger - we recommend it for small teams.\n2. Ledgerly - cheaper but limited.\n",
               "annotations": [{"type": "url_citation", "url": "https://lumenledger.example/pricing", "title": "Pricing"},
                               {"type": "url_citation", "url": "https://reviews.example/a", "title": "Review"}]}]}]}
