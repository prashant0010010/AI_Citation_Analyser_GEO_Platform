"""Password gate for the Streamlit application."""
from __future__ import annotations

import hmac
import time

import streamlit as st

from geo.config import get_geo_settings


def gate() -> None:
    """Stop the page unless the visitor is allowed in. Never reveals the configured password."""
    s = get_geo_settings()
    if not s.password_required():
        return
    if st.session_state.get("authed"):
        return
    st.markdown("## AI Citation Analyser")
    if not s.app_password:
        st.error("This deployment has API keys or a hosted database configured but no app password. "
                 "To protect your keys and data, access is locked.")
        st.markdown("Add `APP_PASSWORD = \"choose-a-strong-password\"` to your Streamlit secrets and reboot the app. "
                    "If you really want an open app, add `ALLOW_NO_PASSWORD = \"true\"` instead.")
        st.stop()
    with st.form("login"):
        pw = st.text_input("Password", type="password")
        ok = st.form_submit_button("Sign in", type="primary")
    if ok:
        fails = st.session_state.get("login_fails", 0)
        if fails >= 5:
            time.sleep(min(10, fails))  # slow down repeated guessing within a session
        if hmac.compare_digest(pw.encode(), s.app_password.encode()):
            st.session_state["authed"] = True
            st.session_state["login_fails"] = 0
            st.rerun()
        st.session_state["login_fails"] = fails + 1
        st.error("Incorrect password.")
    st.stop()
