import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from geo import services
from geo.db import repo
from geo.monitoring.metrics import delta
from views import common as c

c.page_title("Historical Trends", "See how visibility changes from run to run.")
c.db_ready()
proj = c.current_project()
obs = repo.observations(proj["id"])
if not obs:
    c.empty_state("No history yet", "History starts with your first collection run. Run the collection again later to see a trend.")
    st.stop()
df = pd.DataFrame(obs)
df["observed_at"] = pd.to_datetime(df["observed_at"])
METRICS = {"mention_rate": "Mention rate", "recommendation_rate": "Recommendation rate", "citation_rate": "Citation rate",
           "share_of_mentions": "Share of mentions", "unique_cited_domains": "Unique cited domains", "citation_frequency": "Citation frequency"}
proj_df = df[df["scope"] == "project"]
if proj_df["run_id"].nunique() < 2:
    st.info("Only one run exists so far. Trends need at least two runs.")

tab1, tab2, tab3, tab4 = st.tabs(["Project trend", "By provider and prompt", "Competitors", "Compare two runs"])
with tab1:
    pick = st.multiselect("Metrics", list(METRICS), default=["mention_rate", "recommendation_rate", "citation_rate"], format_func=METRICS.get)
    fig = go.Figure()
    for k in pick:
        d = proj_df[proj_df["metric"] == k]
        fig.add_scatter(x=d["observed_at"], y=d["value"], mode="lines+markers", name=METRICS[k])
    c.show_chart(c.plot_layout(fig, 360))
with tab2:
    scope = st.radio("Group by", ["provider", "prompt"], horizontal=True)
    metric = st.selectbox("Metric", list(METRICS), format_func=METRICS.get, key="m2")
    d = df[(df["scope"] == scope) & (df["metric"] == metric)]
    fig = go.Figure()
    for k, g in d.groupby("scope_key"):
        fig.add_scatter(x=g["observed_at"], y=g["value"], mode="lines+markers", name=(k[:50] or "all"))
    c.show_chart(c.plot_layout(fig, 360))
with tab3:
    d = df[(df["scope"] == "competitor") & (df["metric"].isin(["mention_rate"]))]
    fig = go.Figure()
    me = proj_df[proj_df["metric"] == "mention_rate"]
    fig.add_scatter(x=me["observed_at"], y=me["value"], mode="lines+markers", name=proj["brand"] + " (target)", line=dict(width=3))
    for k, g in d.groupby("scope_key"):
        fig.add_scatter(x=g["observed_at"], y=g["value"], mode="lines+markers", name=k)
    fig.update_layout(yaxis_title="Mention rate %")
    c.show_chart(c.plot_layout(fig, 360))
    if d.empty:
        st.caption("Add competitors and re-run a collection to track them over time.")
with tab4:
    runs = [r for r in repo.list_runs(proj["id"], "collection", 100) if r["status"] in ("completed", "partial")]
    if len(runs) < 2:
        st.caption("Two completed runs are needed to compare.")
    else:
        a, b = st.columns(2)
        r_new = a.selectbox("Newer run", runs, format_func=c.runs_label, index=0)
        r_old = b.selectbox("Older run", runs, format_func=c.runs_label, index=1)
        names = [x["name"] for x in proj["competitors"]]
        from geo.monitoring import metrics as mx
        mn = mx.compute(repo.answers_for_runs([r_new["id"]], False), names)
        mo = mx.compute(repo.answers_for_runs([r_old["id"]], False), names)
        rows = [{"Metric": METRICS[k], "Older": mo[k], "Newer": mn[k], "Change": delta(mn[k], mo[k])} for k in METRICS]
        for n in names:
            rows.append({"Metric": f"{n} mention rate", "Older": mo["competitors"][n]["mention_rate"], "Newer": mn["competitors"][n]["mention_rate"],
                         "Change": delta(mn["competitors"][n]["mention_rate"], mo["competitors"][n]["mention_rate"])})
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption("AI answers vary between runs. Treat changes of a few points as noise.")
