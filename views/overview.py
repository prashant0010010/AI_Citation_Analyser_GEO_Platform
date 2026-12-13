import plotly.graph_objects as go
import streamlit as st

from geo import services
from geo.providers import REGISTRY
from views import common as c

c.page_title("Overview", "Brand visibility across AI answers for the selected project.")
c.db_ready()
c.sqlite_notice()
proj = c.current_project()
snap = services.snapshot(proj["id"])
m = snap["metrics"]

if not m:
    c.empty_state("No monitoring data yet", "Add prompts to this project, then run a collection on the AI Visibility Monitoring page. Your first results appear here.")
    a, b = st.columns(2)
    a.page_link("views/projects.py", label="Manage prompts and competitors")
    b.page_link("views/monitoring.py", label="Run a collection")
    st.stop()

prev = snap["previous"] or {}
items = []
for label, key in (("Mention rate", "mention_rate"), ("Recommendation rate", "recommendation_rate"), ("Citation rate", "citation_rate"), ("Share of mentions", "share_of_mentions")):
    d, cls = c.delta_parts(m[key], prev.get(key))
    items.append((label, c.fmt_pct(m[key]), d, cls))
items.append(("Unique cited domains", str(m["unique_cited_domains"]), f"{m['total_citations']} citations", ""))
c.kpi_row(items)

cqs = (c.repo.list_analysis_results(proj["id"], 1) or [None])[0]
st.write("")
left, right = st.columns([3, 2])
with left:
    st.subheader("Visibility by provider")
    rows = list(snap["by_provider"].items())
    fig = go.Figure()
    names = [REGISTRY[p].display_name if p in REGISTRY else p for p, _ in rows]
    for label, key, color in (("Mention", "mention_rate", c.AMBER), ("Recommendation", "recommendation_rate", c.BLUE), ("Citation", "citation_rate", c.GREEN)):
        fig.add_bar(name=label, x=names, y=[v[key] or 0 for _, v in rows], marker_color=color)
    fig.update_layout(barmode="group", yaxis=dict(range=[0, 100], title="% of answers"))
    c.show_chart(c.plot_layout(fig, 310))
with right:
    st.subheader("Citation Quality Score")
    if cqs and cqs["cqs"] is not None:
        st.markdown(c.kpi("Latest full analysis", f"{cqs['cqs']:.0f} / 100", cqs["band"]), unsafe_allow_html=True)
        for v in cqs["pillars"].values():
            st.progress(min(1.0, (v["score"] or 0) / 100), text=f"{v['name']}: {'n/a' if v['score'] is None else round(v['score'])}")
    else:
        c.empty_state("No full analysis yet", "Run one from New Analysis to add the 16 metric Citation Quality Score here.")

st.subheader("Key findings")
for f in snap["findings"]:
    st.markdown(f"- {f}")
if snap["actions"]:
    with st.expander("Recommended actions", expanded=False):
        for a_ in snap["actions"]:
            st.markdown(f"- {a_}")

st.subheader("Recent runs")
runs = c.repo.list_runs(proj["id"], limit=8)
if runs:
    st.dataframe([{"Run": r["id"], "Type": r["kind"], "Status": r["status"], "Started": r["started_at"].strftime("%d %b %Y %H:%M"), "Trigger": r["trigger"]} for r in runs],
                 hide_index=True, width="stretch")
st.caption(f"Latest collection: run #{snap['run']['id']}. Answers come from provider APIs and can differ from consumer chat or search experiences.")
