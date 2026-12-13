import streamlit as st

from geo import discovery
from geo.db import repo
from geo.providers.base import domain_of
from geo.validation import ValidationError, clean_website
from views import common as c

c.page_title("Source Explorer", "Three kinds of sources, kept apart: AI citations, search discovered pages and pages you provide.")
c.db_ready()
proj = c.current_project()
st.markdown(c.badge("AI citation", "ai") + "returned by an AI provider in an answer. " + c.badge("Search discovered", "search") + "found by a search API, not cited by any AI. "
            + c.badge("User provided", "user") + "added by you.", unsafe_allow_html=True)

t1, t2, t3 = st.tabs(["AI citations", "Discover with search", "Your sources"])
with t1:
    runs = [r for r in repo.list_runs(proj["id"], "collection", 30) if r["status"] in ("completed", "partial")]
    if not runs:
        c.empty_state("No AI citations yet", "Run a collection with web search enabled. Citations returned by providers are listed here.")
    else:
        scope = st.radio("Runs", ["Latest run", "All runs"], horizontal=True)
        answers = repo.answers_for_runs([runs[0]["id"]] if scope == "Latest run" else [r["id"] for r in runs], include_text=False)
        cites = [dict(x, provider=a["provider"], prompt=a["prompt_text"]) for a in answers for x in a["citations"]]
        if not cites:
            c.empty_state("No citations returned", "The providers returned no citations. Enable web search or use Perplexity, which always cites.")
        else:
            from collections import Counter
            dom = Counter(x["domain"] for x in cites if x["domain"])
            own = {x["domain"] for x in cites if x["is_target"]}
            c.kpi_row([("Citations", str(len(cites))), ("Unique domains", str(len(dom))), ("To your domain", str(sum(1 for x in cites if x["is_target"]))),
                       ("To competitors", str(sum(1 for x in cites if x["is_competitor"])))])
            st.write("")
            st.subheader("Top cited domains")
            st.dataframe([{"Domain": d, "Citations": n, "Type": "Your domain" if d in own else "Third party"} for d, n in dom.most_common(30)], hide_index=True, width="stretch")
            flt = st.text_input("Filter citations by domain or title")
            st.dataframe([{"Provider": x["provider"], "Prompt": x["prompt"][:60], "Domain": x["domain"], "Title": x["title"], "URL": x["url"], "Yours": x["is_target"], "Competitor": x["competitor_name"]}
                          for x in cites if not flt or flt.lower() in (x["domain"] + x["title"]).lower()], hide_index=True, width="stretch")
            st.caption("Gemini grounding links are Google redirect URLs, so the domain shown comes from the source title Gemini supplies.")
with t2:
    avail = discovery.available_providers()
    if not avail:
        c.empty_state("No search provider configured", "Add TAVILY_API_KEY or BRAVE_API_KEY (or GOOGLE_CSE_API_KEY with GOOGLE_CSE_ID) to Streamlit secrets. Settings lists the exact names.")
    else:
        default_q = next((p["text"] for p in proj["prompts"] if p["active"]), proj["brand"])
        a, b, d = st.columns([5, 2, 1])
        q = a.text_input("Search query", default_q)
        prov = b.selectbox("Provider", avail)
        n = d.number_input("Results", 3, 20, 10)
        if st.button("Search", type="primary"):
            try:
                hits = discovery.discover(q, prov, int(n))
                st.session_state["hits"] = [h.__dict__ for h in hits]
                st.session_state["hits_q"] = (q, prov)
            except discovery.DiscoveryError as e:
                st.error(str(e))
        hits = st.session_state.get("hits", [])
        if hits:
            sel = st.multiselect("Select pages to save and use in the analysis", [h["url"] for h in hits],
                                 format_func=lambda u: next(f"{h['domain']} | {h['title'][:70]}" for h in hits if h["url"] == u))
            st.dataframe([{"Domain": h["domain"], "Title": h["title"], "Snippet": h["snippet"][:140], "URL": h["url"]} for h in hits], hide_index=True, width="stretch")
            if st.button("Save results"):
                qq, pp = st.session_state["hits_q"]
                added = repo.save_sources(proj["id"], "search_discovered", pp, qq, hits)
                for s in repo.list_sources(proj["id"], "search_discovered"):
                    if s["url"] in sel:
                        repo.set_source_selected(s["id"], True)
                st.success(f"Saved {added} new source(s). Selected pages are fetched when you run New Analysis.")
        stored = repo.list_sources(proj["id"], "search_discovered")
        if stored:
            st.subheader("Saved search results")
            for s in stored[:40]:
                x, y = st.columns([8, 2])
                x.markdown(c.badge("Search discovered", "search") + f"[{s['title'][:90] or s['url']}]({s['url']})  \n{s['domain']}", unsafe_allow_html=True)
                use = y.toggle("Use in analysis", s["selected"], key=f"sel{s['id']}")
                if use != s["selected"]:
                    repo.set_source_selected(s["id"], use)
                    st.rerun()
        st.caption("Search results are not AI citations. Pages are fetched only when you run an analysis, and robots.txt is respected for automated discovery.")
with t3:
    with st.form("usr", clear_on_submit=True):
        url = st.text_input("Page URL", placeholder="https://reviews.example.com/your-brand")
        title = st.text_input("Label (optional)")
        if st.form_submit_button("Add source"):
            try:
                u = clean_website(url, required=True)
                repo.save_sources(proj["id"], "user_provided", "", "", [{"url": u, "title": title, "snippet": "", "domain": domain_of(u)}])
                for s in repo.list_sources(proj["id"], "user_provided"):
                    if s["url"] == u:
                        repo.set_source_selected(s["id"], True)
                st.success("Source added and selected for analysis.")
                st.rerun()
            except ValidationError as e:
                st.error(str(e))
    mine = repo.list_sources(proj["id"], "user_provided")
    if not mine:
        c.empty_state("No sources of your own", "Add review pages, news items or directory listings that you want analysed.")
    for s in mine:
        x, y, z = st.columns([7, 2, 1])
        x.markdown(c.badge("User provided", "user") + f"[{s['title'] or s['url']}]({s['url']})", unsafe_allow_html=True)
        use = y.toggle("Use in analysis", s["selected"], key=f"us{s['id']}")
        if use != s["selected"]:
            repo.set_source_selected(s["id"], use)
            st.rerun()
        if z.button("Remove", key=f"ud{s['id']}"):
            repo.delete_source(s["id"])
            st.rerun()
