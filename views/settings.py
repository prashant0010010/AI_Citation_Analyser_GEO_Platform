import streamlit as st

from geo import discovery
from geo.config import get_geo_settings
from geo.db import repo
from geo.monitoring.metrics import FORMULAS
from geo.providers import build_provider, provider_statuses
from geo.providers.base import ProviderError
from views import common as c

c.page_title("Settings", "Connection status for providers, search, database and security. Secrets are never displayed.")
s = get_geo_settings()
tab1, tab2, tab3, tab4 = st.tabs(["AI providers", "Search and database", "Security", "Metric definitions"])
with tab1:
    st.caption("Keys are read from Streamlit secrets or environment variables. Missing keys never break the app. The manual analysis workflow needs none.")
    names = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "perplexity": "PERPLEXITY_API_KEY"}
    for p in provider_statuses():
        x, y, z = st.columns([2, 3, 2])
        x.markdown(f"**{p['name']}**")
        y.markdown((c.badge("Configured", "rec") if p["configured"] else c.badge("Not configured", "warn")) + f"`{p['model']}`  secret: `{names[p['key']]}`", unsafe_allow_html=True)
        if z.button("Test connection", key=f"t{p['key']}", disabled=not p["configured"], help="Sends one tiny real request. It uses a few tokens."):
            try:
                st.success(f"{p['name']}: {build_provider(p['key']).ping()}")
            except ProviderError as e:
                st.error(str(e))
        st.caption(p["notes"])
    st.info("API answers can differ from the consumer ChatGPT, Gemini, Claude or Perplexity experiences. Provider, model, method and time are stored with every answer.")
with tab2:
    st.subheader("Source discovery")
    avail = discovery.available_providers()
    st.write("Configured: " + (", ".join(avail) if avail else "none. Set TAVILY_API_KEY or BRAVE_API_KEY."))
    st.subheader("Database")
    info = c.boot_database()
    if info["ok"]:
        st.write(f"Backend: **{info['backend']}**, host: {info['host']}, schema version {info['schema_version']}")
        st.success("Persistent hosted database.") if info["persistent"] else st.warning("Local SQLite file. Not persistent on Streamlit Community Cloud. Set DATABASE_URL to Supabase or Neon.")
        st.json(repo.counts())
    else:
        st.error(info["error"])
with tab3:
    st.write("App password: " + ("set" if s.app_password else "not set"))
    st.write("API key (for n8n): " + ("set" if s.api_key and len(s.api_key) >= 16 else "not set or shorter than 16 characters"))
    st.write("Gate active: " + ("yes" if s.password_required() else "no"))
    if st.button("Sign out") and st.session_state.get("authed"):
        st.session_state["authed"] = False
        st.rerun()
with tab4:
    for k, (n, f) in FORMULAS.items():
        st.markdown(f"**{n}**  \n{f}")
    st.caption("These visibility metrics are separate from the Citation Quality Score, whose formulas are unchanged. See the Methodology page for the classic scoring.")
    st.page_link("pages/methodology.py", label="Open the classic Methodology page")
