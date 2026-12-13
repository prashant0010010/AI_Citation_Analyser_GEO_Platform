"""Shared interface helpers: theme, cards, project selector and database guard."""
from __future__ import annotations

import html
import re
from typing import Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from geo import services
from geo.db import repo
from geo.db.session import DatabaseError, database_info, init_db
from geo.monitoring import detect

AMBER, BLUE, GREEN, PURPLE, PINK, GREY = "#E3A008", "#5B8DEF", "#4FB286", "#B58AF0", "#F472B6", "#8A8A93"
PALETTE = [AMBER, BLUE, GREEN, PURPLE, PINK, GREY]
UP, DOWN = "#4FB286", "#E5645C"

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, .stMarkdown, .stMarkdown p, h1, h2, h3, h4, h5, label, button p, input, textarea, [data-testid="stSidebarNav"] span:not([data-testid="stIconMaterial"]) { font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif; }
.block-container { padding-top: 2.2rem; max-width: 1280px; }
h1 { font-weight: 650; letter-spacing: -0.02em; font-size: 1.75rem !important; margin-bottom: 0.15rem; }
h2, h3 { font-weight: 600; letter-spacing: -0.01em; }
[data-testid="stSidebar"] { background: #121214; border-right: 1px solid #222226; }
.geo-sub { color: #8f8f98; font-size: 0.95rem; margin-bottom: 1.2rem; }
.geo-brand { font-weight: 700; font-size: 1.05rem; letter-spacing: -0.01em; padding: 0.2rem 0 0.8rem 0; }
.geo-brand span { color: #E3A008; }
.kpi { background: #17171A; border: 1px solid #26262B; border-top: 2px solid #E3A008; border-radius: 10px; padding: 14px 16px; height: 100%; }
.kpi .l { color: #8f8f98; font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.06em; font-weight: 600; }
.kpi .v { font-size: 1.9rem; font-weight: 650; letter-spacing: -0.02em; line-height: 1.25; margin-top: 2px; }
.kpi .d { font-size: 0.8rem; margin-top: 2px; color: #8f8f98; }
.kpi .d.up { color: #4FB286; } .kpi .d.down { color: #E5645C; }
.panel { background: #17171A; border: 1px solid #26262B; border-radius: 10px; padding: 16px 18px; }
.empty { background: #141417; border: 1px dashed #34343a; border-radius: 12px; padding: 34px 24px; text-align: center; }
.empty .t { font-weight: 600; font-size: 1.05rem; margin-bottom: 6px; }
.empty .s { color: #8f8f98; max-width: 560px; margin: 0 auto; }
.badge { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 0.72rem; font-weight: 600; border: 1px solid #34343a; color: #c9c9cf; margin-right: 6px; }
.badge.ai { border-color: #E3A008; color: #E3A008; } .badge.search { border-color: #5B8DEF; color: #5B8DEF; } .badge.user { border-color: #4FB286; color: #4FB286; }
.badge.rec { border-color: #4FB286; color: #4FB286; } .badge.warn { border-color: #E5645C; color: #E5645C; }
.answer { background: #131316; border: 1px solid #26262B; border-radius: 10px; padding: 14px 16px; line-height: 1.6; white-space: pre-wrap; font-size: 0.93rem; }
.answer mark.t { background: rgba(227,160,8,0.28); color: #ffd36b; border-radius: 3px; padding: 0 2px; }
.answer mark.c { background: rgba(91,141,239,0.25); color: #a9c3ff; border-radius: 3px; padding: 0 2px; }
div[data-testid="stMetric"] { background: #17171A; border: 1px solid #26262B; border-radius: 10px; padding: 10px 14px; }
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def page_title(title: str, subtitle: str = "") -> None:
    st.title(title)
    if subtitle:
        st.markdown(f'<div class="geo-sub">{html.escape(subtitle)}</div>', unsafe_allow_html=True)


def kpi(label: str, value: str, delta: Optional[str] = None, direction: str = "") -> str:
    d = f'<div class="d {direction}">{html.escape(delta)}</div>' if delta else ""
    return f'<div class="kpi"><div class="l">{html.escape(label)}</div><div class="v">{html.escape(value)}</div>{d}</div>'


def kpi_row(items: list[tuple]) -> None:
    cols = st.columns(len(items))
    for c, it in zip(cols, items):
        c.markdown(kpi(*it), unsafe_allow_html=True)


def fmt_pct(v) -> str:
    return "n/a" if v is None else f"{v:.0f}%"


def delta_parts(cur, prev, suffix: str = " pts") -> tuple[Optional[str], str]:
    if cur is None or prev is None:
        return None, ""
    d = cur - prev
    if abs(d) < 0.5:
        return "no change", ""
    return f"{'+' if d > 0 else ''}{d:.0f}{suffix} vs previous run", "up" if d > 0 else "down"


def empty_state(title: str, text: str) -> None:
    st.markdown(f'<div class="empty"><div class="t">{html.escape(title)}</div><div class="s">{html.escape(text)}</div></div>', unsafe_allow_html=True)


def badge(text: str, cls: str = "") -> str:
    return f'<span class="badge {cls}">{html.escape(text)}</span>'


ORIGIN_BADGE = {"ai_provider": ("AI citation", "ai"), "search_discovered": ("Search discovered", "search"), "user_provided": ("User provided", "user")}


def plot_layout(fig: go.Figure, height: int = 320, legend: bool = True) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=28, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color="#c9c9cf", family="Inter, sans-serif", size=12), colorway=PALETTE, showlegend=legend,
                      legend=dict(orientation="h", y=1.12, x=0, font=dict(size=11)), hoverlabel=dict(bgcolor="#1f1f23", font_color="#ececef"))
    fig.update_xaxes(gridcolor="#26262B", zeroline=False, linecolor="#34343a")
    fig.update_yaxes(gridcolor="#26262B", zeroline=False, linecolor="#34343a")
    return fig


def show_chart(fig: go.Figure, key: Optional[str] = None) -> None:
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


# ------------------------------------------------------------------ database guard
@st.cache_resource(show_spinner=False)
def boot_database() -> dict:
    try:
        init_db()
        repo.fail_stale_runs(90)
        return database_info()
    except DatabaseError as exc:
        return {"ok": False, "error": str(exc), "backend": "unavailable", "persistent": False}


def db_ready() -> bool:
    """Show a helpful panel and stop the page when the database is unavailable."""
    info = boot_database()
    if info["ok"]:
        return True
    st.error("The database is not available, so this page cannot load saved data.")
    st.write(info.get("error", ""))
    st.markdown("Set `DATABASE_URL` in Streamlit secrets to your Supabase or Neon connection string. See the Settings page and the README database guide. "
                "The original manual analysis workflow still works without a database.")
    st.stop()
    return False


def sqlite_notice() -> None:
    info = boot_database()
    if info.get("ok") and not info.get("persistent"):
        st.warning("This app is using a local SQLite file. On Streamlit Community Cloud that file is erased on restart or redeploy. "
                   "Add a hosted PostgreSQL `DATABASE_URL` (Supabase or Neon) to keep history. See Settings.")


# ------------------------------------------------------------------ project selector
def current_project(required: bool = True) -> Optional[dict]:
    """Sidebar project picker shared by every page. Returns the full project dict."""
    projects = repo.list_projects()
    if not projects:
        if required:
            empty_state("No projects yet", "Create your first project on the Projects page. A project holds the brand, competitors and the prompts you want to monitor.")
            st.page_link("views/projects.py", label="Go to Projects")
            st.stop()
        return None
    ids = [p["id"] for p in projects]
    cur = st.session_state.get("pid")
    if cur not in ids:
        cur = ids[0]
    with st.sidebar:
        st.markdown("##### Project")
        pid = st.selectbox("Project", ids, index=ids.index(cur), format_func=lambda i: next(p["name"] for p in projects if p["id"] == i),
                           label_visibility="collapsed", key="pid_select")
    st.session_state["pid"] = pid
    return repo.get_project(pid)


# ------------------------------------------------------------------ text highlighting
def highlight(text: str, project: dict) -> str:
    spans: list[tuple[int, int, str]] = []
    for s in services._subjects(project):
        pat = detect.compile_subject(s)
        if pat:
            spans += [(m.start(), m.end(), "t" if s.kind == "target" else "c") for m in pat.finditer(text)]
    spans.sort()
    out, pos = [], 0
    for a, b, cls in spans:
        if a < pos:
            continue
        out.append(html.escape(text[pos:a]))
        out.append(f'<mark class="{cls}">{html.escape(text[a:b])}</mark>')
        pos = b
    out.append(html.escape(text[pos:]))
    return "".join(out)


def runs_label(r: dict) -> str:
    return f"#{r['id']}  {r['started_at'].strftime('%d %b %Y %H:%M')}  ({r['status']}, {r['trigger']})"


def df_pct(v):
    return None if v is None else round(float(v), 1)
