import streamlit as st

from geo.db import repo
from geo.providers import REGISTRY, provider_statuses
from geo.validation import ValidationError, validate_project, validate_prompt
from views import common as c

c.page_title("Projects", "Create projects, edit brand details and manage the prompts you monitor.")
c.db_ready()
c.sqlite_notice()
statuses = {p["key"]: p for p in provider_statuses()}


def project_form(key: str, p: dict | None):
    p = p or {}
    with st.form(key):
        a, b = st.columns(2)
        name = a.text_input("Project name", p.get("name", ""))
        brand = b.text_input("Target brand", p.get("brand", ""), help="The brand name exactly as people write it.")
        website = a.text_input("Website URL", p.get("website", ""), placeholder="https://www.example.com")
        aliases = b.text_input("Brand aliases", ", ".join(p.get("aliases", [])), help="Comma separated alternative names or domains.")
        industry = a.text_input("Industry", p.get("industry", ""))
        country = b.text_input("Target country", p.get("country", ""))
        market = a.text_input("Target market", p.get("market", ""), placeholder="Small businesses, B2B")
        provs = b.multiselect("Preferred AI providers", list(REGISTRY), default=p.get("providers", []),
                              format_func=lambda k: REGISTRY[k].display_name + ("" if statuses[k]["configured"] else " (no key)"))
        desc = st.text_area("Business description", p.get("description", ""), height=90)
        return st.form_submit_button("Save project", type="primary"), dict(name=name, brand=brand, website=website, aliases=aliases, industry=industry,
                                                                           country=country, market=market, providers=provs, description=desc)


tab_new, tab_edit = st.tabs(["Create project", "Edit and prompts"])
with tab_new:
    ok, data = project_form("create", None)
    if ok:
        try:
            created = repo.create_project(validate_project(data, list(REGISTRY)))
            st.session_state["pid"] = created["id"]
            st.success(f"Project created: {created['name']}. Add prompts in the next tab.")
            st.rerun()
        except ValidationError as e:
            st.error(str(e))

with tab_edit:
    proj = c.current_project(required=False)
    if not proj:
        c.empty_state("No projects yet", "Create a project in the first tab.")
    else:
        st.caption(f"Project id: {proj['id']}. The API and n8n workflows use this number.")
        ok, data = project_form(f"edit{proj['id']}", proj)
        if ok:
            try:
                repo.update_project(proj["id"], validate_project(data, list(REGISTRY)))
                st.success("Project updated.")
                st.rerun()
            except ValidationError as e:
                st.error(str(e))
        st.subheader("Monitoring prompts")
        st.caption("Prompts are the questions sent to every provider. Use the natural questions your customers ask.")
        with st.form(f"addp{proj['id']}", clear_on_submit=True):
            txt = st.text_area("Add prompts, one per line", height=90, placeholder="best accounting software for small businesses")
            if st.form_submit_button("Add prompts"):
                added, errs = 0, []
                for line in txt.splitlines():
                    if line.strip():
                        try:
                            repo.add_prompt(proj["id"], validate_prompt(line))
                            added += 1
                        except ValidationError as e:
                            errs.append(str(e))
                if added:
                    st.success(f"Added {added} prompt(s).")
                for e in errs:
                    st.warning(e)
                if added:
                    st.rerun()
        for pr in proj["prompts"]:
            x, y, z = st.columns([8, 1.4, 1.4])
            x.write(pr["text"])
            act = y.toggle("Active", pr["active"], key=f"act{pr['id']}")
            if act != pr["active"]:
                repo.update_prompt(pr["id"], active=act)
                st.rerun()
            if z.button("Delete", key=f"dp{pr['id']}"):
                repo.delete_prompt(pr["id"])
                st.rerun()
        if not proj["prompts"]:
            c.empty_state("No prompts", "Add at least one prompt to start monitoring.")
        st.divider()
        with st.expander("Delete this project"):
            st.warning("This permanently deletes the project with all its answers, history and reports.")
            confirm = st.text_input("Type the project name to confirm")
            if st.button("Delete project", type="primary", disabled=confirm != proj["name"]):
                repo.delete_project(proj["id"])
                st.session_state.pop("pid", None)
                st.rerun()
