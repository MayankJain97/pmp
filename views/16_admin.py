from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from pmp.rbac import ROLES, can_manage_user, has_perm
from pmp.services import analytics, auth
from pmp.services import questions as Q
from pmp.services.content import task_index
from pmp.ui.session import guard, local_df, safe
from pmp.ui.theme import esc, hero, kpi_row, note, pill, plotly_layout

user = guard("learn.view", "admin")
if not any(has_perm(user.role, p) for p in ("analytics.view", "users.manage_students", "questions.review")):
    st.error("You do not have access to this page.")
    st.stop()
hero("Admin Dashboard", f"Signed in as {ROLES[user.role]}")

tab_names = []
if has_perm(user.role, "analytics.view"):
    tab_names.append("Usage analytics")
if has_perm(user.role, "users.manage_students"):
    tab_names.append("Users")
if has_perm(user.role, "questions.review"):
    tab_names.append("Question review")
if has_perm(user.role, "audit.view"):
    tab_names.append("Audit log")
if has_perm(user.role, "settings.manage"):
    tab_names.append("System")
tabs = dict(zip(tab_names, st.tabs(tab_names)))

if "Usage analytics" in tabs:
    with tabs["Usage analytics"]:
        c1, c2, c3, c4 = st.columns(4)
        rng = c1.date_input("Date range", (date.today() - timedelta(days=30), date.today()))
        role = c2.selectbox("Role", ["All"] + list(ROLES))
        users = auth.list_users(user) if has_perm(user.role, "users.manage_students") else []
        uid = c3.selectbox("User", [None] + [u["id"] for u in users],
                           format_func=lambda i: "All users" if i is None else next(u["username"] for u in users if u["id"] == i))
        evt = c4.selectbox("Activity type", ["All", "login", "page_view", "question_attempt", "lesson_opened", "lesson_completed",
                                             "mock_complete", "flashcard_review", "bookmark", "download", "import"])
        start, end = (rng if isinstance(rng, tuple) and len(rng) == 2 else (date.today() - timedelta(days=30), date.today()))
        ov = analytics.admin_overview(user, start, end, None if role == "All" else role, uid, None if evt == "All" else evt)
        kpi_row([
            ("Registered users", ov["total_users"], f"{ov['active_accounts']} active · {ov['inactive_accounts']} disabled", "#3157D5"),
            ("DAU / WAU / MAU", f"{ov['dau']} / {ov['wau']} / {ov['mau']}", "users with any activity", "#12A89D"),
            ("Approx. active time", f"{ov['total_active_min'] / 60:.1f} h", f"avg {ov['avg_active_min']:.0f} min per user", "#7856D8"),
            ("Most-used module", max(ov["modules"], key=ov["modules"].get).replace("_", " ").capitalize() if ov["modules"] else "-", "", "#F2B84B"),
        ])
        st.caption(ov["label"])
        g1, g2 = st.columns(2)
        if ov["trend"]:
            g1.plotly_chart(plotly_layout(px.line(x=list(ov["trend"].keys()), y=list(ov["trend"].values()), markers=True,
                                                  labels={"x": "Day", "y": "Active users"}, title="Engagement trend"), 260),
                            width="stretch")
        if ov["modules"]:
            g2.plotly_chart(plotly_layout(px.bar(x=list(ov["modules"].keys()), y=list(ov["modules"].values()),
                                                 labels={"x": "Module", "y": "Page views"}, title="Most-used modules"), 260),
                            width="stretch")
        if ov["domains"]:
            st.plotly_chart(plotly_layout(px.pie(names=list(ov["domains"].keys()), values=list(ov["domains"].values()),
                                                 hole=0.5, title="Most-practised domains"), 260), width="stretch")
        if ov["user_level_allowed"]:
            st.markdown("##### Per-user activity")
            st.caption("Users who opted out of individual visibility are hidden from Admins (Super Admins see all).")
            st.dataframe(local_df(ov["per_user"]), hide_index=True, width="stretch")
            if has_perm(user.role, "analytics.export") and not ov["per_user"].empty:
                # Generate (and audit) the export only when an admin actually asks for it
                if st.button("Prepare CSV export", icon=":material/download:"):
                    st.session_state["_admin_csv"] = analytics.export_csv(user, ov["per_user"])
                if st.session_state.get("_admin_csv"):
                    st.download_button("Download CSV", st.session_state["_admin_csv"], "pmp_user_activity.csv",
                                       "text/csv", on_click="ignore")
        else:
            note("Your role sees aggregate statistics only.")

if "Users" in tabs:
    with tabs["Users"]:
        users = auth.list_users(user)
        st.dataframe(local_df(users), hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("##### Create user")
            allowed = [r for r in ROLES if can_manage_user(user.role, r)]
            with st.form("newuser", clear_on_submit=True):
                un = st.text_input("Username")
                fn = st.text_input("Full name")
                em = st.text_input("Email (optional)")
                rl = st.selectbox("Role", allowed, format_func=ROLES.get, index=allowed.index("student") if "student" in allowed else 0)
                pw = st.text_input("Temporary password", type="password", help="User must change it at first sign-in")
                if st.form_submit_button("Create", type="primary"):
                    try:
                        auth.create_user(user, un.strip(), pw, rl, fn.strip(), em.strip() or None)
                        st.success(f"Created {un}.")
                        st.rerun()
                    except (auth.AuthError, Exception) as e:
                        st.error(str(e))
        with c2:
            st.markdown("##### Manage user")
            others = [u for u in users if u["id"] != user.id]
            if others:
                t = st.selectbox("User", others, format_func=lambda u: f"{u['username']} ({ROLES[u['role']]})")
                a, b = st.columns(2)
                if a.button("Disable" if t["active"] else "Enable", width="stretch"):
                    safe(auth.set_active, user, t["id"], not t["active"])
                    st.rerun()
                if b.button("Issue password reset code", width="stretch"):
                    code = safe(auth.issue_reset_token, user, t["id"])
                    if code:
                        st.code(code, language=None)
                        st.caption("Give this one-time code to the user privately. Valid 60 minutes. It is not shown again.")
                if has_perm(user.role, "users.manage_all"):
                    nr = st.selectbox("Change role", list(ROLES), index=list(ROLES).index(t["role"]), format_func=ROLES.get)
                    if nr != t["role"] and st.button("Apply role change"):
                        safe(auth.set_role, user, t["id"], nr)
                        st.rerun()
                    with st.popover("Delete user permanently"):
                        st.warning(f"This permanently deletes {t['username']} and all their attempts, notes and activity. It cannot be undone.")
                        if st.text_input("Type the username to confirm") == t["username"]:
                            if st.button("Delete", type="primary"):
                                safe(auth.delete_user, user, t["id"])
                                st.rerun()
            else:
                st.caption("No other users yet.")

if "Question review" in tabs:
    with tabs["Question review"]:
        counts = Q.status_counts()
        st.markdown(" ".join(pill(f"{k}: {counts[k]}", "grey") for k in ["generated", "draft", "reviewed", "approved", "rejected",
                                                                           "published", "imported"]) +
                    pill(f"target: {counts['target']} (not achieved)", "gold"), unsafe_allow_html=True)
        tidx = task_index()
        c1, c2, c3 = st.columns(3)
        stf = c1.selectbox("Status", Q.REVIEW_STATES)
        tf = c2.selectbox("Task", ["All"] + list(tidx))
        srcf = c3.selectbox("Source", ["All", "original", "imported"])
        qs = Q.filter_questions(user.id, statuses=[stf], tasks=None if tf == "All" else [tf],
                                source_type=None if srcf == "All" else srcf)
        st.caption(f"{len(qs)} question(s)")
        for q in qs[:40]:
            with st.expander(f"{q['qid']} · {q['task_code']} · {q['difficulty']} · {q['approach']}"):
                st.markdown(f"**{esc(q['stem'])}**")
                for o in q["options"]:
                    st.markdown(f"- {'✔' if o['key'] in q['correct'] else '·'} **{o['key']}.** {esc(o['text'])} "
                                f"<span class='pm-muted'>{esc(q['option_explanations'].get(o['key'], ''))}</span>",
                                unsafe_allow_html=True)
                st.markdown(f"**Explanation:** {q['explanation']}")
                st.caption(f"{q['source_attribution']} · flags: {q['flagged_count']}")
                st.markdown("Review checklist: correct answer · unambiguous wording · explanation for every option · "
                            "ECO mapping · difficulty · current terminology")
                cols = st.columns(4)
                for col, s_ in zip(cols, ["reviewed", "approved", "published", "rejected"]):
                    if col.button(s_.title(), key=f"{q['qid']}_{s_}", disabled=s_ == q["review_status"] or
                                  (s_ in ("approved", "published") and not has_perm(user.role, "questions.approve"))):
                        safe(Q.set_review_status, user, q["id"], s_)
                        st.rerun()
        if len(qs) > 40:
            st.caption("Showing first 40.")
        st.markdown("##### Flags from learners")
        fl = Q.open_flags()
        if fl:
            st.dataframe(pd.DataFrame(fl), hide_index=True, width="stretch")
        else:
            st.caption("No open flags.")
        if st.button("Scan bank for near-duplicate wording"):
            d = Q.find_internal_duplicates()
            if d:
                st.dataframe(pd.DataFrame(d), hide_index=True)
            else:
                st.success("No near-duplicates found (similarity ≥ 0.88).")

if "Audit log" in tabs:
    with tabs["Audit log"]:
        st.dataframe(local_df(analytics.audit_entries(user)), hide_index=True, width="stretch", height=480)

if "System" in tabs:
    with tabs["System"]:
        from pmp.config import get_settings

        cfg = get_settings()
        st.markdown(f"**Database:** {'SQLite (local development only)' if cfg.is_sqlite else 'PostgreSQL'}")
        if cfg.is_sqlite:
            st.warning("SQLite on Streamlit Community Cloud is wiped on restart. Use PostgreSQL for real users.")
        st.markdown(f"**Session policy:** idle {cfg.session_idle_minutes} min · max {cfg.session_max_minutes} min · "
                    f"lockout after {cfg.max_failed_logins} failed logins for {cfg.lockout_minutes} min")
        st.markdown(f"**AI drafting:** {'configured' if cfg.anthropic_api_key else 'not configured'}")
        st.markdown("##### Data retention")
        days = st.number_input("Delete activity events older than (days)", 30, 3650, 365)
        if st.button("Purge old activity events"):
            n = safe(analytics.purge_activity, user, int(days))
            if n is not None:
                st.success(f"Deleted {n} event(s).")
        st.markdown("##### Backups")
        st.markdown("Run `python scripts/backup.py` (JSON export of all tables) on a schedule, and enable your PostgreSQL "
                    "provider's automated backups. Restore with `python scripts/restore.py <file>`.")
