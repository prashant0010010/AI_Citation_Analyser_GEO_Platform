# Architecture and notes on the original code

## Components

```
Browser --> Streamlit app (app.py, views/)  --+
                                              +--> geo/ services --> PostgreSQL (Supabase or Neon)
n8n --HTTPS--> FastAPI (api/main.py) ---------+          |
                                                         +--> provider APIs (OpenAI, Gemini, Anthropic, Perplexity)
                                                         +--> search APIs (Tavily, Brave, Google CSE)
                                                         +--> original engine (analyzers/, core/, collectors/, reporting/)
```

| Folder or file | Role |
|---|---|
| `app.py`, `views/` | New dashboard: ten pages, theme, password gate |
| `classic_app.py`, `pages/` | The original app and pages, unchanged. The pages are registered (hidden) in the new app so their links work |
| `geo/config.py` | Settings from environment or Streamlit secrets. Never logs secrets |
| `geo/db/` | SQLAlchemy models, automatic schema creation, repository functions |
| `geo/providers/` | One adapter per AI provider behind `AnswerProvider`. Add a provider by subclassing and registering it in `geo/providers/__init__.py` |
| `geo/discovery/` | Search source discovery and robots.txt check |
| `geo/monitoring/` | Mention detection, metrics, findings |
| `geo/services.py` | Collection runs, full analysis, snapshots, reports. Shared by the UI and the API |
| `geo/reporting/` | Monitoring PDF. The original PDF module is untouched |
| `api/` | REST API for n8n |
| `n8n/` | Seven importable workflows |
| `analyzers/`, `core/`, `collectors/`, `config/`, `reporting/`, `providers/`, `utils/`, `models/` | The original analysis engine, byte for byte unchanged |

## What the original code actually contains (checked against the supplied ZIP)

* 16 metrics in four pillars: Structural Extractability, Fact and Information Density, Entity Clarity and Relationship Mapping, Cross-Platform Authority. Equal pillar weights (0.25), metric weights in `config/scoring.py`.
* Manual workflow: Define, Source Collection, Analysis, Results, Citation Opportunities, Report, plus Methodology and Settings.
* A 49 test suite, all passing before and after the upgrade.

Differences from the description in the request, documented rather than invented:

1. The original providers (Gemini, OpenAI, Anthropic in `providers/`) are used only for optional subtopic suggestions and commentary. They never collect AI answers. Original AI answers are pasted by the user. Collection of real answers, and Perplexity, are new.
2. The original search module (Brave, Google CSE) only suggests candidate external sources. It has no Tavily support and no discovery stored in a database. The new `geo/discovery` adds those; the original module is unchanged.
3. The original keeps all state in Streamlit session memory. There was no database, no history and no API.
4. The original competitor support is a list of names and domains used for citation share and mention share inside one analysis. Tracking over time is new.
5. The original `.streamlit/secrets.example.toml` and `runtime.txt` were replaced by `.streamlit/secrets.toml.example` and `.python-version`. The original README is in `docs/CLASSIC_ANALYSER_README.md`.

## Regression protection

`tests/geo/test_regression_original.py` stores a SHA-256 for every original Python file and the original demo scores. It fails if any original module changes (only `app.py` was replaced, and its original is `classic_app.py`) or if the CQS, the four pillar scores or any of the 16 metric scores differ.

## Security notes

* Dashboard password via `APP_PASSWORD`, constant-time comparison. With keys or a hosted database configured and no password, the app locks itself unless `ALLOW_NO_PASSWORD=true`.
* API key via `GEO_API_KEY`, constant-time comparison, lockout after repeated failures, rate limit, strict request validation, no secrets in errors or logs.
* Secrets come only from environment variables or Streamlit secrets. `.env` and `secrets.toml` are in `.gitignore`. The ZIP contains placeholders only.
* Database errors are reported without the connection string. Provider errors are redacted for the key value.
* URL fetching reuses the original SSRF protection (private ranges blocked).

## Verification status

| Area | Status |
|---|---|
| Original 49 tests | Passed before and after |
| Original modules byte identical, CQS, pillars and 16 metric scores identical to original | Verified by automated test |
| Provider adapters (OpenAI, Gemini, Anthropic, Perplexity), retries, rate limits, errors, citation extraction | Verified with mocked HTTP responses in each provider's documented shape. **Not verified against the live services** |
| Search discovery (Tavily, Brave, Google CSE) | Mocked only. Google CSE has no dedicated test |
| Database creation, persistence, CRUD, history | Verified on SQLite. PostgreSQL URL handling tested. **Not run against a live Supabase or Neon server** |
| Mention detection, metrics, findings, overrides | Verified by unit tests |
| Full analysis through the original engine with collected answers | Verified offline with pasted page content. Fetching a live target page and live discovery were not exercised |
| PDF reports (monitoring and original) | Generated and text-checked in tests and reviewed visually |
| REST API | Verified with the FastAPI test client, and started in a clean environment from `requirements-api.txt` |
| n8n workflows | Structure, connections, credential references and absence of secrets verified by tests. **Not imported into a live n8n instance and not run** |
| Streamlit app | Starts, and all pages render with and without data (Streamlit AppTest). Visual layout was checked in a headless browser |
| Streamlit Community Cloud, Render, Railway deployment | **Not performed from here** |
| Email delivery | Not implemented. An optional, disabled, untested email node is included in two n8n workflows |
