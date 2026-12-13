import json
from pathlib import Path

import requests
import streamlit as st

from config.settings import BASE_DIR
from geo.config import get_geo_settings
from geo.db import repo
from views import common as c

c.page_title("Automation", "Connect n8n or any scheduler to the API. The dashboard works without it.")
c.db_ready()
s = get_geo_settings()
api_ready = bool(s.api_key and len(s.api_key) >= 16)

c.kpi_row([("API key", "Set" if api_ready else "Not set", "GEO_API_KEY on the API service" if not api_ready else "", ""),
           ("API URL", s.public_api_url or "Not set", "PUBLIC_API_URL secret", "")])
st.write("")
st.markdown("""**Architecture.** Streamlit Community Cloud hosts this dashboard. n8n and the REST API run elsewhere (the API on Render or Railway, n8n on n8n Cloud or your own server).
Both the dashboard and the API read and write the same hosted PostgreSQL database, so runs started by n8n show up here.""")

t1, t2, t3 = st.tabs(["Connection", "Workflows", "Automated runs"])
with t1:
    if not s.public_api_url:
        st.info("Add PUBLIC_API_URL (for example https://your-api.onrender.com) to Streamlit secrets to test the connection from here.")
    elif st.button("Test API connection", type="primary"):
        try:
            r = requests.get(s.public_api_url.rstrip("/") + "/health", timeout=20)
            st.success(f"API responded: {r.json()}") if r.ok else st.error(f"The API answered HTTP {r.status_code}.")
        except Exception as e:
            st.error(f"Could not reach the API ({type(e).__name__}). A free Render service may need up to a minute to wake up.")
    st.markdown("**Endpoints** (send `Authorization: Bearer <GEO_API_KEY>`)")
    st.dataframe([
        {"Method": "GET", "Path": "/health", "Purpose": "Status, no authentication"},
        {"Method": "GET", "Path": "/v1/projects", "Purpose": "List projects"},
        {"Method": "POST", "Path": "/v1/projects/{id}/collect", "Purpose": "Collect AI answers (async or wait)"},
        {"Method": "POST", "Path": "/v1/projects/{id}/analyze", "Purpose": "Full analysis with the original 16 metrics"},
        {"Method": "GET", "Path": "/v1/runs/{run_id}", "Purpose": "Poll a run"},
        {"Method": "GET", "Path": "/v1/projects/{id}/metrics", "Purpose": "Latest visibility metrics and findings"},
        {"Method": "GET", "Path": "/v1/projects/{id}/history", "Purpose": "Historical observations"},
        {"Method": "POST", "Path": "/v1/projects/{id}/sources/discover", "Purpose": "Search discovery"},
        {"Method": "POST", "Path": "/v1/projects/{id}/reports", "Purpose": "Create weekly, monthly or on demand PDF"},
        {"Method": "GET", "Path": "/v1/reports/{id}/download", "Purpose": "Download a PDF"},
    ], hide_index=True, width="stretch")
with t2:
    st.caption("Import these into n8n (Workflows, Import from file). They contain no secrets. Edit the Config node after import. Full steps are in docs/N8N_GUIDE.md.")
    for f in sorted((BASE_DIR / "n8n").glob("*.json")):
        wf = json.loads(f.read_text(encoding="utf-8"))
        x, y = st.columns([6, 2])
        x.markdown(f"**{wf.get('name', f.stem)}**  \n`{f.name}`, {len([n for n in wf['nodes'] if 'stickyNote' not in n['type']])} nodes")
        y.download_button("Download", f.read_bytes(), file_name=f.name, mime="application/json", key=f.name)
with t3:
    runs = [r for r in repo.list_runs(limit=40) if r["trigger"] in ("api", "n8n", "schedule")]
    if not runs:
        c.empty_state("No automated runs yet", "Runs started through the API appear here with trigger 'api'.")
    else:
        st.dataframe([{"Run": r["id"], "Project": r["project_id"], "Type": r["kind"], "Status": r["status"], "Started": r["started_at"].strftime("%d %b %Y %H:%M"), "Error": r["error"][:80]} for r in runs],
                     hide_index=True, width="stretch")
