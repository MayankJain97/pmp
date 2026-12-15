"""PMP Mastery - entry point.  Run locally with:  streamlit run app.py"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _find_package_dir() -> Path | None:
    """Locate the folder that contains the `pmp` package. Normally ROOT/src, but tolerate common
    upload layouts (package at the repo root, or the whole ZIP folder uploaded as a subfolder)."""
    for cand in (ROOT / "src", ROOT, ROOT / "pmp-mastery" / "src"):
        if (cand / "pmp" / "__init__.py").is_file() and (cand / "pmp" / "config.py").is_file():
            return cand
    return None


_PKG_DIR = _find_package_dir()
if _PKG_DIR is not None and str(_PKG_DIR) not in sys.path:
    sys.path.insert(0, str(_PKG_DIR))

import logging  # noqa: E402

import streamlit as st  # noqa: E402

if _PKG_DIR is None:  # explain a broken upload instead of a bare ModuleNotFoundError
    expected = ["src/pmp/__init__.py", "src/pmp/config.py", "src/pmp/db.py", "src/pmp/models.py",
                "src/pmp/services/__init__.py", "src/pmp/ui/__init__.py", "views/01_dashboard.py",
                "data/syllabus/eco_2026_07.json", "requirements.txt"]
    missing = [p for p in expected if not (ROOT / p).exists()]
    present = sorted(p.name + ("/" if p.is_dir() else "") for p in ROOT.iterdir() if not p.name.startswith(".git"))
    st.error("The app's code package (`src/pmp`) was not found in this deployment, so the app cannot start. "
             "Usually some folders did not upload to GitHub. Upload the missing files from the ZIP, keeping "
             "the same folder structure.")
    st.markdown("**Missing:**\n" + "\n".join(f"- `{p}`" for p in missing))
    st.markdown("**Found at the repository root:** " + ", ".join(f"`{p}`" for p in present))
    st.stop()

from pmp.config import get_settings  # noqa: E402
from pmp.db import explain_db_error, init_db, reset_engine  # noqa: E402
from pmp.rbac import ROLES, has_perm  # noqa: E402
from pmp.services import auth  # noqa: E402
from pmp.services.content import seed_all  # noqa: E402
from pmp.ui.session import current_user  # noqa: E402
from pmp.ui.theme import apply_theme, esc  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("pmp")

st.set_page_config(page_title="PMP Mastery", page_icon=":material/school:", layout="wide",
                   initial_sidebar_state="expanded")
apply_theme()


@st.cache_resource(show_spinner="Preparing the database...", max_entries=1)
def _bootstrap(db_url: str) -> dict:
    # Keyed on the URL, so saving a corrected DATABASE_URL takes effect without a reboot
    reset_engine(db_url)
    init_db()
    counts = seed_all()
    log.info("Database ready; seeded %s", counts)
    return counts


try:
    _bootstrap(get_settings().database_url)
except Exception as e:  # surface config problems clearly
    log.exception("Startup failed")
    st.error(f"Could not connect to the database. {explain_db_error(e, get_settings().database_url)}")
    st.caption(f"Error type: {type(e).__name__}. Full details are in the server log (Manage app).")
    st.stop()


def login_screen() -> None:
    # No navigation exists before sign-in: hide the sidebar and its toggle entirely
    st.markdown('<style>[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],'
                '[data-testid="stExpandSidebarButton"]{display:none}</style>', unsafe_allow_html=True)
    left, mid, right = st.columns([1, 2, 1])
    with mid:
        st.markdown(
            '<div class="pm-hero" style="text-align:center"><h1 style="white-space:nowrap">PMP Mastery</h1>'
            '<p class="sub">Your complete PMP exam preparation workspace - aligned to the PMI Exam Content Outline (July 2026)</p></div>',
            unsafe_allow_html=True)
        if msg := st.session_state.pop("flash", None):
            st.info(msg)
        n_users = auth.user_count()
        if n_users == 0:
            st.subheader("Create the first Super Admin")
            cfg = get_settings()
            if not cfg.bootstrap_token:
                st.warning("No users exist yet. Set ADMIN_BOOTSTRAP_TOKEN in secrets/.env and reload, "
                           "or run `python scripts/create_admin.py` on the server.")
                return
            with st.form("bootstrap"):
                tok = st.text_input("Bootstrap token", type="password")
                un = st.text_input("Username")
                fn = st.text_input("Full name")
                em = st.text_input("Email (optional, needed for SSO)")
                pw = st.text_input("Password", type="password", help="At least 10 characters with letters and numbers")
                pw2 = st.text_input("Confirm password", type="password")
                if st.form_submit_button("Create Super Admin", type="primary", width="stretch"):
                    if pw != pw2:
                        st.error("Passwords do not match.")
                    else:
                        try:
                            auth.bootstrap_super_admin(tok, un.strip(), pw, fn.strip(), em.strip() or None)
                            st.success("Super Admin created. Sign in below.")
                            st.rerun()
                        except auth.AuthError as e:
                            st.error(str(e))
            return

        t_login, t_reset = st.tabs(["Sign in", "Reset password"])
        with t_login:
            with st.form("login"):
                un = st.text_input("Username")
                pw = st.text_input("Password", type="password")
                if st.form_submit_button("Sign in", type="primary", width="stretch"):
                    try:
                        _, token = auth.login(un.strip(), pw)
                        st.session_state["token"] = token
                        st.rerun()
                    except auth.AuthError as e:
                        st.error(str(e))
            try:
                if "auth" in st.secrets:
                    if st.button("Sign in with single sign-on (OIDC)", width="stretch"):
                        st.login()
                    if getattr(st.user, "is_logged_in", False) and st.user.get("email"):
                        try:
                            _, token = auth.login_oidc(st.user.get("email"))
                            st.session_state["token"] = token
                            st.rerun()
                        except auth.AuthError as e:
                            st.error(str(e))
            except Exception:
                pass
        with t_reset:
            st.caption("Ask an administrator for a one-time reset code (valid 60 minutes).")
            with st.form("reset"):
                un = st.text_input("Username", key="r_un")
                code = st.text_input("Reset code", type="password")
                pw = st.text_input("New password", type="password")
                if st.form_submit_button("Reset password", width="stretch"):
                    try:
                        auth.reset_password(un.strip(), code.strip(), pw)
                        st.success("Password changed. Sign in with your new password.")
                    except auth.AuthError as e:
                        st.error(str(e))
        st.markdown('<p class="pm-muted" style="text-align:center;margin-top:14px">Not affiliated with or endorsed by PMI. '
                    'PMP, PMBOK and PMI are marks of Project Management Institute, Inc.</p>', unsafe_allow_html=True)


user = current_user()
if user is None:
    login_screen()
    st.stop()

P = "views/"
pages = {
    "Learn": [
        st.Page(P + "01_dashboard.py", title="Dashboard", icon=":material/space_dashboard:", default=True),
        st.Page(P + "02_study_planner.py", title="Study Planner", icon=":material/event_note:"),
        st.Page(P + "03_syllabus.py", title="PMP Syllabus", icon=":material/account_tree:"),
        st.Page(P + "04_learning_modules.py", title="Learning Modules", icon=":material/menu_book:"),
        st.Page(P + "05_book_workspace.py", title="Book Workspace", icon=":material/auto_stories:"),
        st.Page(P + "06_visual_learning.py", title="Visual Learning", icon=":material/schema:"),
    ],
    "Practise": [
        st.Page(P + "07_question_bank.py", title="Question Bank", icon=":material/quiz:"),
        st.Page(P + "08_mock_exams.py", title="Mock Exams", icon=":material/timer:"),
        st.Page(P + "09_flashcards.py", title="Flashcards", icon=":material/style:"),
        st.Page(P + "10_formula_lab.py", title="Formula Lab", icon=":material/calculate:"),
        st.Page(P + "11_mistake_notebook.py", title="Mistake Notebook", icon=":material/edit_note:"),
    ],
    "Track": [
        st.Page(P + "12_my_progress.py", title="My Progress", icon=":material/insights:"),
        st.Page(P + "13_source_library.py", title="Source Library", icon=":material/library_books:"),
        st.Page(P + "14_updates.py", title="Updates", icon=":material/update:"),
        st.Page(P + "15_profile.py", title="User Profile", icon=":material/person:"),
    ],
}
# Hide what the role cannot use (pages also enforce permissions themselves)
if not has_perm(user.role, "questions.practice"):  # read-only auditor
    pages.pop("Practise", None)
    pages["Learn"] = [st.Page(P + "03_syllabus.py", title="PMP Syllabus", icon=":material/account_tree:", default=True)] + [
        p for p in pages["Learn"] if p.title not in {"Dashboard", "Study Planner", "PMP Syllabus"}]
    pages["Track"] = [p for p in pages["Track"] if p.title in {"Source Library", "User Profile"}]
if any(has_perm(user.role, p) for p in ("analytics.view", "users.manage_students", "questions.review")):
    pages["Admin"] = [st.Page(P + "16_admin.py", title="Admin Dashboard", icon=":material/admin_panel_settings:")]

with st.sidebar:
    st.markdown(f"### PMP Mastery\n<span style='opacity:.8'>{esc(user.full_name)} · {esc(ROLES.get(user.role, user.role))}</span>",
                unsafe_allow_html=True)

nav = st.navigation(pages, position="sidebar", expanded=True)

if user.must_change_password and nav.title != "User Profile":
    st.warning("Please change your temporary password in **User Profile** before continuing.")

with st.sidebar:
    st.divider()
    if st.button("Sign out", icon=":material/logout:", width="stretch"):
        auth.logout(st.session_state.pop("token", None))
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        st.rerun()
    st.caption("Practice estimates are internal and are not official PMI scores.")

nav.run()
