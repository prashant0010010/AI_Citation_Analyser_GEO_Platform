import streamlit as st

from geo import services
from geo.db import repo
from views import common as c

c.page_title("Reports", "Generate and download PDF reports. Stored reports persist in the database.")
c.db_ready()
proj = c.current_project()

a, b = st.columns([2, 3])
kind = a.selectbox("Report type", ["on_demand", "weekly", "monthly"], format_func=lambda k: {"on_demand": "On demand (latest run)", "weekly": "Weekly (last 7 days)", "monthly": "Monthly (last 30 days)"}[k])
b.caption("Includes project overview, brand visibility, provider and competitor comparison, cited domains, history, the latest Citation Quality Score and recommendations.")
if st.button("Generate PDF report", type="primary"):
    try:
        with st.spinner("Building the PDF"):
            rec = services.generate_report(proj["id"], kind)
        st.success(f"Report created: {rec['filename']}")
    except services.ServiceError as e:
        st.error(str(e))

reports = repo.list_reports(proj["id"])
if not reports:
    c.empty_state("No reports yet", "Generate a report after at least one collection run. A full analysis also stores the original detailed PDF here.")
for r in reports:
    x, y, z, w = st.columns([5, 2, 2, 1])
    x.write(r["filename"])
    y.caption(f"{r['kind'].replace('_', ' ')}  |  {r['created_at'].strftime('%d %b %Y %H:%M')}  |  {r['size_bytes'] / 1024:.0f} KB")
    full = repo.get_report(r["id"])
    z.download_button("Download", full["pdf"], file_name=r["filename"], mime="application/pdf", key=f"dl{r['id']}")
    if w.button("Delete", key=f"rd{r['id']}"):
        repo.delete_report(r["id"])
        st.rerun()
st.caption("Reports are stored in your database, not on the server disk. Emailing reports is not built in. An optional, untested email node is included in the n8n weekly and monthly workflows.")
