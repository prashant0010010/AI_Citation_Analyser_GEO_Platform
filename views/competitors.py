import plotly.graph_objects as go
import streamlit as st

from geo import services
from geo.db import repo
from geo.validation import ValidationError, validate_competitor
from views import common as c

c.page_title("Competitors", "Track the brands that appear next to yours in AI answers.")
c.db_ready()
proj = c.current_project()

with st.form("addc", clear_on_submit=True):
    a, b, d = st.columns([3, 3, 3])
    name, domain, aliases = a.text_input("Competitor name"), b.text_input("Domain", placeholder="example.com"), d.text_input("Aliases", help="Comma separated")
    if st.form_submit_button("Add competitor", type="primary"):
        try:
            repo.add_competitor(proj["id"], validate_competitor({"name": name, "domain": domain, "aliases": aliases}))
            st.success("Competitor added. Re-run a collection to include it in new answers.")
            st.rerun()
        except ValidationError as e:
            st.error(str(e))

if not proj["competitors"]:
    c.empty_state("No competitors tracked", "Add competitors above. Competitor domains let the app recognise citations that point to them.")
    st.stop()

for comp in proj["competitors"]:
    x, y, z, w = st.columns([3, 3, 3, 1])
    nm = x.text_input("Name", comp["name"], key=f"n{comp['id']}", label_visibility="collapsed")
    dm = y.text_input("Domain", comp["domain"], key=f"d{comp['id']}", label_visibility="collapsed")
    al = z.text_input("Aliases", ", ".join(comp["aliases"]), key=f"a{comp['id']}", label_visibility="collapsed")
    if w.button("Remove", key=f"r{comp['id']}"):
        repo.delete_competitor(comp["id"])
        st.rerun()
    if nm != comp["name"] or dm != comp["domain"] or al != ", ".join(comp["aliases"]):
        try:
            repo.update_competitor(comp["id"], validate_competitor({"name": nm, "domain": dm, "aliases": al}))
            st.rerun()
        except ValidationError as e:
            st.error(str(e))

snap = services.snapshot(proj["id"])
m = snap["metrics"]
st.subheader("Visibility comparison")
if not m:
    c.empty_state("No monitoring data yet", "Run a collection to compare your brand with these competitors.")
    st.stop()
brands = [proj["brand"], *m["competitors"].keys()]
ment = [m["mention_rate"], *[v["mention_rate"] for v in m["competitors"].values()]]
rec = [m["recommendation_rate"], *[v["recommendation_rate"] for v in m["competitors"].values()]]
fig = go.Figure()
fig.add_bar(name="Mention rate", x=brands, y=[v or 0 for v in ment], marker_color=c.AMBER)
fig.add_bar(name="Recommendation rate", x=brands, y=[v or 0 for v in rec], marker_color=c.BLUE)
fig.update_layout(barmode="group", yaxis=dict(range=[0, 100], title="% of answers"))
c.show_chart(c.plot_layout(fig, 340))
st.dataframe([{"Brand": b, "Mention rate %": c.df_pct(x), "Recommendation rate %": c.df_pct(y),
               "Mention answers": (m["mention_count"] if i == 0 else m["competitors"][b]["mention_count"]),
               "Citations to own domain": (m["citation_frequency"] if i == 0 else m["competitors"][b]["citation_frequency"])}
              for i, (b, x, y) in enumerate(zip(brands, ment, rec))], hide_index=True, width="stretch")
st.caption(f"Share of observed brand mentions for {proj['brand']}: {c.fmt_pct(m['share_of_mentions'])}. It counts only the brands tracked here.")
