import json

import streamlit as st

from pmp.db import session_scope
from pmp.models import User
from pmp.rbac import ROLES
from pmp.services import analytics, auth
from pmp.ui.session import guard
from pmp.ui.theme import hero, note

user = guard("learn.view", "profile")
hero("User Profile", "Your account, password and privacy controls")

with session_scope() as s:
    u = s.get(User, user.id)
    info = {"username": u.username, "full_name": u.full_name, "email": u.email or "", "role": u.role,
            "created": u.created_at, "last_login": u.last_login, "logins": u.login_count, "consent": u.analytics_consent}

c1, c2 = st.columns(2)
with c1:
    st.markdown("#### Account")
    with st.form("prof"):
        fn = st.text_input("Full name", info["full_name"])
        em = st.text_input("Email (used for single sign-on)", info["email"])
        consent = st.checkbox("Allow administrators to see my individual activity (aggregate statistics are always collected)",
                              info["consent"])
        if st.form_submit_button("Save profile"):
            with session_scope() as s:
                uu = s.get(User, user.id)
                uu.full_name, uu.analytics_consent = fn.strip(), consent
                uu.email = em.strip() or None
            st.success("Saved.")
    st.caption(f"Role: {ROLES.get(info['role'])} · member since {info['created']:%d %b %Y} · {info['logins']} logins")
with c2:
    st.markdown("#### Change password")
    if user.must_change_password:
        st.warning("You are using a temporary password. Please change it now.")
    with st.form("pw"):
        old = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password", help="At least 10 characters with letters and numbers")
        new2 = st.text_input("Confirm new password", type="password")
        if st.form_submit_button("Change password", type="primary"):
            if new != new2:
                st.error("Passwords do not match.")
            else:
                try:
                    auth.change_password(user.id, old, new)
                    st.success("Password changed. Please sign in again.")
                    st.session_state.pop("token", None)
                    st.rerun()
                except auth.AuthError as e:
                    st.error(str(e))

st.markdown("#### Your data")
note("You can download everything the portal stores about your activity. To delete your account and data, ask a Super Admin "
     "(deletion is audited).")
data = analytics.export_my_data(user.id) if st.toggle("Prepare my data export") else None
if data:
    st.download_button("Download my data (JSON)", json.dumps(data, default=str, indent=1), "my_pmp_data.json")
