# AI Citation Analyser and GEO Monitoring Platform

A GEO (generative engine optimisation) analytics product. It keeps the original 16 metric **AI Citation Analyser** and adds automated collection of real AI answers, brand mention and recommendation tracking, competitor comparison, citation and source analysis, persistent history, PDF reports, a REST API and importable n8n workflows.

* **Dashboard:** Streamlit, deployable on Streamlit Community Cloud (no Docker).
* **Database:** hosted PostgreSQL (Supabase or Neon). Tables are created automatically.
* **Providers:** OpenAI, Google Gemini, Anthropic and Perplexity through their documented APIs.
* **Automation:** optional FastAPI service plus seven n8n workflows.
* **Original analyser:** untouched and still works with no keys and no database.

## What you set up

| Service | Where | Purpose | Required |
|---|---|---|---|
| Dashboard | Streamlit Community Cloud | The app you use | Yes |
| Database | Supabase or Neon (free tiers exist) | Saves projects, answers and history | Yes, for history |
| AI provider keys | OpenAI, Gemini, Anthropic, Perplexity | Collect answers | At least one for monitoring |
| API service | Render or Railway | Lets n8n call the platform | Only for n8n |
| n8n | n8n Cloud or self-hosted | Schedules and reports | Optional |

Start here: **[docs/DEPLOY_STREAMLIT.md](docs/DEPLOY_STREAMLIT.md)**.

## Dashboard pages

Overview, New Analysis, AI Visibility Monitoring, Projects, Competitors, Historical Trends, Source Explorer, Reports, Automation, Settings. The nine original pages stay available from New Analysis (Classic manual workflow tab).

| Page | What it does |
|---|---|
| Overview | Headline visibility metrics, provider chart, Citation Quality Score, findings, recent runs |
| New Analysis | Runs the original 16 metric engine for a project using collected AI answers, selected sources and a target page. The Classic tab opens the original manual workflow |
| AI Visibility Monitoring | Runs collections, shows answers with highlighted mentions, mention reasons, citations and a manual correction control |
| Projects | Create, edit and delete projects and manage prompts |
| Competitors | Manage competitors and compare visibility |
| Historical Trends | Trend charts by project, provider, prompt and competitor, plus run to run comparison |
| Source Explorer | AI citations, search discovered pages and your own sources, kept separate |
| Reports | Generate weekly, monthly or on demand PDF reports stored in the database |
| Automation | API status, endpoint list, n8n workflow downloads, automated run log |
| Settings | Provider, search, database and security status, connection tests, metric definitions |

## Key design rules

* **Nothing is invented.** Citations are stored only when the provider API returned them. Search results and your own URLs are stored separately and labelled differently.
* **API answers are not consumer app answers.** Provider, model, collection method and time are saved with every answer and printed in reports.
* **A keyword is not a recommendation.** Detection reads sentence context, credits wording to the nearest brand, checks negation and list rank, and stores a reason and confidence. You can correct any classification.
* **Original scoring is unchanged.** The visibility metrics are separate. Tests assert that all original Python files are byte identical and that the demo CQS, pillars and 16 metric scores match the original.

## Run locally

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env      # optional, fill in what you have
streamlit run app.py
```

macOS or Linux: `source .venv/bin/activate` and `cp .env.example .env`. Without `DATABASE_URL` a local SQLite file is used (not persistent on Streamlit Cloud). The original standalone app: `streamlit run classic_app.py`. The API: `uvicorn api.main:app --port 8000`. Tests: `pytest`.

## Documentation

* [Deploy on Streamlit Community Cloud](docs/DEPLOY_STREAMLIT.md)
* [Database setup (Supabase or Neon)](docs/DATABASE_SETUP.md)
* [API keys and credentials](docs/API_KEYS.md)
* [Deploy the API service (Render or Railway)](docs/API_DEPLOY.md)
* [Connect n8n](docs/N8N_GUIDE.md)
* [Metrics and detection rules](docs/METRICS.md)
* [Architecture and notes on the original code](docs/ARCHITECTURE.md)
* [Troubleshooting](docs/TROUBLESHOOTING.md)
* [Original analyser README](docs/CLASSIC_ANALYSER_README.md)

## Verification status

See the last section of [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). In short: the code, database, API, reports, workflow files and dashboard are covered by an automated test suite (the 49 original tests plus new ones). Calls to the real provider, search, Supabase, Neon, Render and n8n services have **not** been run, because no credentials or hosted accounts were available. Those integrations are tested against mocked responses that follow each provider's documented format.

## License

See LICENSE.
