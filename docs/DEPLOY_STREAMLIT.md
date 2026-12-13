# Deploy on Streamlit Community Cloud

Time needed: about 30 minutes. You need a GitHub account, a Streamlit Community Cloud account (sign in with GitHub) and a free Supabase or Neon database.

## 1. Put the project on GitHub

1. Unzip the download. You get a folder containing `app.py`, `requirements.txt` and more.
2. Create a repository on github.com (New repository). Keep it **private** if you prefer. The project contains no secrets.
3. Upload the folder contents so that `app.py` sits at the **top level** of the repository.

Using Git (recommended, the web uploader limits each batch to 100 files):

```powershell
cd path\to\unzipped\folder
git init
git add .
git commit -m "AI Citation Analyser and GEO Monitoring Platform"
git branch -M main
git remote add origin https://github.com/YOUR-NAME/YOUR-REPO.git
git push -u origin main --force
```

To replace the contents of your existing `aicitationanalyser` repository, clone it, delete everything except the `.git` folder, copy the new files in, then `git add -A`, `git commit` and `git push`.

Check on GitHub that `.env` and `.streamlit/secrets.toml` are **not** present (they are in `.gitignore`).

## 2. Create the database

Follow [DATABASE_SETUP.md](DATABASE_SETUP.md) and keep the connection string ready.

## 3. Create the Streamlit app

1. Open share.streamlit.io and choose **Create app**, then deploy from an existing repository.
2. Repository: yours. Branch: `main`. **Main file path: `app.py`**.
3. Open **Advanced settings**: choose Python **3.12** and paste your secrets (step 4).
4. Click **Deploy**. The first build installs the packages and takes a few minutes.

## 4. Secrets

Paste into Advanced settings, Secrets (later: App settings, Secrets). Start from `.streamlit/secrets.toml.example`:

```toml
APP_PASSWORD = "a-long-random-password"
DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/postgres"
OPENAI_API_KEY = "sk-..."          # add the providers you have
PERPLEXITY_API_KEY = "pplx-..."
```

* `APP_PASSWORD` is strongly recommended. If any API key or a hosted database is configured and no password is set, the app **locks itself** and tells you why. Your provider keys cost money when used, so do not leave the app open.
* Secrets are TOML: keep the quotes. Save, and the app restarts.

## 5. First use

1. Sign in with your password.
2. Settings: confirm the database says PostgreSQL and persistent, and that your providers show Configured. Use Test connection to send one small real request per provider.
3. Projects: create a project (brand, website, aliases) and add prompts.
4. Competitors: add competitors with their domains.
5. AI Visibility Monitoring: Run collection.
6. Overview, Historical Trends and Reports now have data. Run the collection again later to build history.

## 6. Optional extras

* Source discovery: add `TAVILY_API_KEY` or `BRAVE_API_KEY`.
* Automation with n8n: deploy the API ([API_DEPLOY.md](API_DEPLOY.md)) and follow [N8N_GUIDE.md](N8N_GUIDE.md).

## Notes

* Collections run while the page is open. A very large run (many prompts times providers) should be started through the API and n8n instead, which keeps working after you close the browser.
* Streamlit Community Cloud apps sleep after inactivity and wake when visited. Data is safe in the database.
* Files written to the app disk do not survive restarts. Reports are therefore stored in the database.
