import streamlit as st

from geo import services
from geo.db import repo
from geo.providers import REGISTRY, provider_statuses
from geo.validation import ValidationError
from views import common as c

c.page_title("AI Visibility Monitoring", "Collect real answers from AI providers and inspect how your brand appears.")
c.db_ready()
c.sqlite_notice()
proj = c.current_project()
statuses = {p["key"]: p for p in provider_statuses()}
active = [p for p in proj["prompts"] if p["active"]]

tab_run, tab_inspect = st.tabs(["Run collection", "Inspect answers"])
with tab_run:
    configured = [k for k, v in statuses.items() if v["configured"]]
    if not configured:
        c.empty_state("No AI provider is configured", "Add at least one API key (OpenAI, Gemini, Anthropic or Perplexity) in Streamlit secrets. See Settings for the exact names.")
    elif not active:
        c.empty_state("No active prompts", "Add prompts to this project first.")
        st.page_link("views/projects.py", label="Go to Projects")
    else:
        default = [p for p in (proj["providers"] or configured) if p in configured] or configured
        provs = st.multiselect("Providers", configured, default=default, format_func=lambda k: f"{REGISTRY[k].display_name} ({statuses[k]['model']})")
        web = st.toggle("Use web search or grounding where the provider supports it", value=True,
                        help="Search-enabled answers can include citations. Perplexity always searches. This is a separate cost on some providers.")
        calls = len(provs) * len(active)
        st.caption(f"This will send {calls} request(s): {len(active)} prompt(s) to {len(provs)} provider(s). Provider usage is billed by each provider.")
        for k in provs:
            st.caption(f"{REGISTRY[k].display_name}: {REGISTRY[k].method_notes}")
        if st.button("Run collection", type="primary", disabled=not provs):
            bar, note = st.progress(0.0), st.empty()
            try:
                res = services.run_collection(proj["id"], provs, None, "manual", web, lambda f, msg: (bar.progress(min(1.0, f)), note.write(msg)))
                s = res["summary"]
                if res["status"] == "failed":
                    st.error("Every request failed. Open Inspect answers to read the provider messages.")
                else:
                    st.success(f"Run #{res['run_id']} {res['status']}: {s['answers_ok']} answers collected, {s['answers_failed']} failed. "
                               f"Mention rate {c.fmt_pct(s['mention_rate'])}, recommendation rate {c.fmt_pct(s['recommendation_rate'])}.")
            except services.ServiceError as e:
                st.error(str(e))

with tab_inspect:
    runs = [r for r in repo.list_runs(proj["id"], "collection", 60)]
    if not runs:
        c.empty_state("No runs yet", "Run a collection to see answers here.")
        st.stop()
    run = st.selectbox("Run", runs, format_func=c.runs_label)
    answers = repo.answers_for_runs([run["id"]])
    snap = services.snapshot(proj["id"], run["id"]) if run["status"] in ("completed", "partial") else None
    if snap and snap["metrics"]:
        m = snap["metrics"]
        c.kpi_row([("Valid answers", str(m["answers_valid"]), f"{m['answers_failed']} failed", ""), ("Mention rate", c.fmt_pct(m["mention_rate"])),
                   ("Recommendation rate", c.fmt_pct(m["recommendation_rate"])), ("Citation rate", c.fmt_pct(m["citation_rate"])),
                   ("Cited domains", str(m["unique_cited_domains"]))])
        st.write("")
        st.dataframe([{"Provider": REGISTRY[p].display_name if p in REGISTRY else p, "Answers": v["answers_valid"], "Mention %": c.df_pct(v["mention_rate"]),
                       "Recommend %": c.df_pct(v["recommendation_rate"]), "Citation %": c.df_pct(v["citation_rate"]), "Share %": c.df_pct(v["share_of_mentions"])}
                      for p, v in snap["by_provider"].items()], hide_index=True, width="stretch")
        st.dataframe([{"Prompt": p, "Answers": v["answers_valid"], "Mention %": c.df_pct(v["mention_rate"]), "Recommend %": c.df_pct(v["recommendation_rate"]),
                       "Citation %": c.df_pct(v["citation_rate"])} for p, v in snap["by_prompt"].items()], hide_index=True, width="stretch")
    elif run["error"]:
        st.error(run["error"])
    st.subheader("Answers")
    f1, f2 = st.columns(2)
    pf = f1.multiselect("Provider filter", sorted({a["provider"] for a in answers}))
    only_err = f2.toggle("Only failed requests")
    for a in answers:
        if (pf and a["provider"] not in pf) or (only_err and a["status"] != "error"):
            continue
        tgt = next((x for x in a["mentions"] if x["subject_type"] == "target"), None)
        tag = "failed" if a["status"] == "error" else (tgt["user_override"] or tgt["mention_type"] if tgt else "")
        with st.expander(f"{REGISTRY[a['provider']].display_name if a['provider'] in REGISTRY else a['provider']}  |  {a['prompt_text'][:70]}  |  {tag}"):
            st.markdown(c.badge(a["model"] or "model n/a") + c.badge(a["collection_method"] or "method n/a") + c.badge(a["collected_at"].strftime("%d %b %Y %H:%M UTC")), unsafe_allow_html=True)
            if a["status"] == "error":
                st.error(a["error"])
                continue
            st.markdown(f'<div class="answer">{c.highlight(a["answer_text"], proj)}</div>', unsafe_allow_html=True)
            u = a["usage"] or {}
            st.caption(f"Tokens in {u.get('input_tokens', 'n/a')}, out {u.get('output_tokens', 'n/a')}. Latency {a['latency_ms']} ms. Highlighted: your brand in amber, competitors in blue.")
            st.markdown("**Detected mentions**")
            for mm in a["mentions"]:
                x, y = st.columns([4, 2])
                x.markdown(f"**{mm['subject_name']}** ({mm['subject_type']}): {mm['user_override'] or mm['mention_type']}"
                           + (f", confidence {mm['confidence']}" if mm["confidence"] else "") + (f", list position {mm['list_rank']}" if mm["list_rank"] else ""))
                x.caption(mm["reason"])
                for ev in mm["evidence"][:2]:
                    x.caption(f'"{ev}"')
                opts = ["", "absent", "mentioned", "listed", "recommended", "discouraged"]
                new = y.selectbox("Correct classification", opts, index=opts.index(mm["user_override"] or ""), key=f"ov{mm['id']}",
                                  format_func=lambda v: "Keep detected" if v == "" else v)
                if new != (mm["user_override"] or ""):
                    try:
                        repo.set_mention_override(mm["id"], new)
                        services._store_observations(proj["id"], run["id"])
                        st.rerun()
                    except ValidationError as e:
                        st.error(str(e))
            if a["citations"]:
                st.markdown("**Citations returned by the provider** " + c.badge("AI citation", "ai"), unsafe_allow_html=True)
                st.dataframe([{"#": x["rank"], "Domain": x["domain"], "Title": x["title"], "URL": x["url"], "Yours": x["is_target"],
                               "Competitor": x["competitor_name"]} for x in a["citations"]], hide_index=True, width="stretch")
            else:
                st.caption("The provider returned no citations for this answer.")
