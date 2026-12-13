# Database setup

The platform needs a persistent PostgreSQL database for history. You create the account and give the app a connection string. **You do not create tables or run SQL.** The app creates and verifies its tables the first time it starts (`geo/db/session.py`, function `init_db`), and records a schema version.

## Option A: Supabase

1. Create an account at supabase.com and a new project. Choose a region near you and set a database password. Save the password.
2. Open the project and click **Connect** (or Project Settings, Database).
3. Copy the **Session pooler** connection string (port 5432). Streamlit Community Cloud connects over IPv4, and the plain "Direct connection" string can require IPv6, so prefer the pooler string.
4. Replace `[YOUR-PASSWORD]` with your password. If the password contains characters such as `@`, `#` or `/`, URL-encode them (`@` becomes `%40`) or choose a password with only letters and numbers.
5. Paste it into secrets as `DATABASE_URL`.

## Option B: Neon

1. Create an account at neon.tech and a project.
2. Copy the connection string from the dashboard (it ends with `?sslmode=require`).
3. Paste it into secrets as `DATABASE_URL`.

## What the app accepts

`postgres://...`, `postgresql://...` and `postgresql+psycopg2://...` all work. SSL is required automatically when the string does not specify it. Connections use a small pool (3 plus 2) so free tiers are not exhausted.

## Checking it works

Open **Settings, Search and database**. You should see backend **postgresql**, "Persistent hosted database" and a schema version. Row counts appear below. If you see a red error, the message explains the likely cause without printing your connection string.

## The same database for the API service

Set the same `DATABASE_URL` on the API service (Render or Railway). The dashboard and n8n then share data.

## Tables

`projects`, `competitors`, `prompts`, `ai_providers`, `analysis_runs`, `ai_answers`, `brand_mentions`, `citations`, `observations`, `discovered_sources`, `analysis_results`, `reports`, `schema_info`.

## Local development

With no `DATABASE_URL` a SQLite file `data/geo_local.db` is used. It is for local work only. On Streamlit Community Cloud that file is erased on every restart, and the app shows a warning in that case.

## Not verified live

The PostgreSQL code path has been tested through SQLAlchemy and the same models on SQLite, plus URL handling. It was not run against a real Supabase or Neon server, because no account was available. If connection fails, see TROUBLESHOOTING.md.
