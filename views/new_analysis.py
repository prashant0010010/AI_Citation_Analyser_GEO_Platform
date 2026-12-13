import streamlit as st

from geo import discovery, services
from geo.db import repo
from views import common as c

c.page_title("New Analysis", "Score a page with the original 16 metric Citation Quality Score, using your project and collected AI answers.")
tab_proj, tab_classic = st.tabs(["Project analysis", "Classic manual workflow"])

with tab_classic:
    st.markdown("The original step by step workflow is unchanged. It needs no API keys and no database. You supply the page, sources and any AI answers yourself.")
    steps = [("pages/new_analysis.py", "1. Define the query and entity"), ("pages/source_collection.py", "2. Collect sources and paste AI answers"),
             ("pages/analysis.py", "3. Run the analysis"), ("pages/results.py", "4. Results and evidence"),
             ("pages/citation_opportunities.py", "5. Citation opportunities"), ("pages/report.py", "6. PDF report"), ("pages/methodology.py", "Methodology")]
    for path, label in steps:
        st.page_link(path, label=label)

with tab_proj:
    c.db_ready()
    proj = c.current_project()
    last = services.latest_collection_run(proj["id"])
    sel = [x for x in repo.list_sources(proj["id"]) if x["selected"]]
    c.kpi_row([("Project", proj["brand"]), ("AI answers available", str(len(repo.answers_for_runs([last["id"]], False))) if last else "0", "from the latest collection" if last else "run a collection first", ""),
               ("Selected sources", str(len(sel)), "from Source Explorer", "")])
    st.write("")
    active = [p["text"] for p in proj["prompts"] if p["active"]]
    if not active:
        c.empty_state("This project has no prompts", "The first active prompt becomes the analysis query. Add one on the Projects page.")
        st.stop()
    a, b = st.columns(2)
    query = a.selectbox("Analysis query", active)
    target = b.text_input("Target page URL", proj["website"], help="The page to score. The home page is a start, a specific product or guide page gives sharper results.")
    pasted = st.text_area("Or paste the page content or HTML", height=100, help="Use this when the site blocks automated access or needs JavaScript. Pasted content takes priority.")
    o1, o2, o3 = st.columns(3)
    collect_first = o1.toggle("Collect fresh AI answers first", value=False, help="Uses your provider keys.")
    disc = o2.toggle("Discover extra sources with search", value=False, disabled=not discovery.available_providers(), help="Needs a search API key.")
    use_ai = o3.toggle("AI commentary (original optional layer)", value=False, help="Never changes scores.")
    if not last and not collect_first:
        st.info("No collected AI answers exist yet. The analysis still runs, but the AI answer metrics will be marked unavailable.")
    if st.button("Run full analysis", type="primary"):
        bar, note = st.progress(0.0), st.empty()
        try:
            res = services.run_full_analysis(proj["id"], collect_first, None, disc, target, pasted, query, "manual", use_ai, lambda f, m: (bar.progress(min(1.0, f)), note.write(m)))
            st.session_state["last_analysis"] = (proj["id"], res["run_id"], res["session"])
            st.success("Analysis complete.")
        except services.ServiceError as e:
            st.error(str(e))

    got = st.session_state.get("last_analysis")
    if got and got[0] == proj["id"]:
        sess = got[2]
        r = sess.results
        sc = r.scoring
        st.subheader("Results")
        items = [("Citation Quality Score", "n/a" if sc["overall"] is None else f"{sc['overall']:.0f}", sc["band"], "")]
        items += [(v["name"], "n/a" if v["score"] is None else f"{v['score']:.0f}", "", "") for v in sc["pillars"].values()]
        c.kpi_row(items)
        for w in r.warnings:
            st.warning(w)
        st.write("")
        st.dataframe([{"#": m.id, "Metric": m.name, "Pillar": m.pillar, "Score": None if m.score is None else round(m.score), "Status": m.status} for m in r.metrics],
                     hide_index=True, width="stretch")
        with st.expander("Evidence for each metric"):
            for m in r.metrics:
                st.markdown(f"**{m.id}. {m.name}**: {'n/a' if m.score is None else round(m.score)} ({m.status})")
                st.caption(m.interpretation)
                for e in m.evidence[:4]:
                    st.markdown(f"- {e}")
        st.subheader("Priority recommendations")
        for rec in r.recommendations[:8]:
            with st.expander(f"{rec.priority}: {rec.metric_name} (score {rec.score:.0f})"):
                st.write(rec.why)
                for act in rec.action:
                    st.markdown(f"- {act}")
        classic = [x for x in repo.list_reports(proj["id"], 10) if x["kind"] == "classic_analysis"]
        if classic:
            full = repo.get_report(classic[0]["id"])
            st.download_button("Download the detailed analysis PDF", full["pdf"], file_name=full["filename"], mime="application/pdf")
        st.caption("Scores are computed by the original analysis engine. The result is also saved to the project for the Overview, Trends and Reports pages.")
