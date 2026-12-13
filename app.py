"""AI Citation Analyser and GEO Monitoring Platform: Streamlit entry point.

Deploy on Streamlit Community Cloud with this file as the main file.
The original standalone analyser is still available as classic_app.py.
"""
import streamlit as st

from config.settings import get_settings, setup_logging

st.set_page_config(page_title="AI Citation Analyser", page_icon=None, layout="wide", initial_sidebar_state="expanded")
setup_logging(get_settings().debug)

from views import auth, common  # noqa: E402

common.inject_css()
auth.gate()
common.boot_database()

platform = [
    st.Page("views/overview.py", title="Overview", default=True),
    st.Page("views/new_analysis.py", title="New Analysis"),
    st.Page("views/monitoring.py", title="AI Visibility Monitoring"),
    st.Page("views/projects.py", title="Projects"),
    st.Page("views/competitors.py", title="Competitors"),
    st.Page("views/trends.py", title="Historical Trends"),
    st.Page("views/sources.py", title="Source Explorer"),
    st.Page("views/reports.py", title="Reports"),
    st.Page("views/automation.py", title="Automation"),
    st.Page("views/settings.py", title="Settings"),
]
# The original nine pages stay registered but hidden, so their own links keep working.
classic = [
    st.Page("pages/home.py", title="Classic Home", url_path="classic-home", visibility="hidden"),
    st.Page("pages/new_analysis.py", title="Classic New Analysis", url_path="classic-new_analysis", visibility="hidden"),
    st.Page("pages/source_collection.py", title="Classic Source Collection", url_path="classic-source_collection", visibility="hidden"),
    st.Page("pages/analysis.py", title="Classic Analysis", url_path="classic-analysis", visibility="hidden"),
    st.Page("pages/results.py", title="Classic Results", url_path="classic-results", visibility="hidden"),
    st.Page("pages/citation_opportunities.py", title="Classic Citation Opportunities", url_path="classic-citation_opportunities", visibility="hidden"),
    st.Page("pages/report.py", title="Classic Report", url_path="classic-report", visibility="hidden"),
    st.Page("pages/methodology.py", title="Methodology", url_path="classic-methodology", visibility="hidden"),
    st.Page("pages/settings.py", title="Classic Settings", url_path="classic-settings", visibility="hidden"),
]
with st.sidebar:
    st.markdown('<div class="geo-brand">AI Citation <span>Analyser</span></div>', unsafe_allow_html=True)
nav = st.navigation([*platform, *classic])
nav.run()
