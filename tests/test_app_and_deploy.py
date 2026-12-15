"""Application startup (Streamlit AppTest) and deployment configuration checks."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted((ROOT / "views").glob("*.py"))


def test_required_repository_files_exist():
    for rel in ["app.py", "requirements.txt", "README.md", ".gitignore", ".env.example", ".streamlit/config.toml",
                ".streamlit/secrets.toml.example", "DEPLOYMENT.md", "alembic.ini", "migrations/env.py"]:
        assert (ROOT / rel).exists(), rel
    assert len(PAGES) == 16


def test_gitignore_protects_secrets_books_and_databases():
    gi = (ROOT / ".gitignore").read_text()
    for pat in [".env", ".streamlit/secrets.toml", "data/private/", "*.pdf", "*.db", "backups/"]:
        assert pat in gi


def test_no_hardcoded_credentials_in_source():
    bad = re.compile(r"(password|secret|api_key)\s*=\s*['\"][^'\"\s]{6,}['\"]", re.I)
    for f in list((ROOT / "src").rglob("*.py")) + PAGES + [ROOT / "app.py"]:
        for line in f.read_text(encoding="utf-8").splitlines():
            assert not bad.search(line), f"{f.name}: {line.strip()}"


def test_requirements_cover_stack():
    req = (ROOT / "requirements.txt").read_text().lower()
    for pkg in ["streamlit", "sqlalchemy", "alembic", "pydantic", "pandas", "plotly", "argon2-cffi", "psycopg", "pytest"]:
        assert pkg in req


def test_postgres_url_normalisation(monkeypatch):
    from pmp.config import get_settings

    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h:5432/db")
    assert get_settings().database_url.startswith("postgresql+psycopg://")


def _app(db_url):
    from streamlit.testing.v1 import AppTest

    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)


def test_app_starts_and_shows_bootstrap_when_empty(db):
    at = _app(db).run()
    assert not at.exception
    assert any("Create the first Super Admin" in s.value for s in at.subheader)


def test_app_login_screen_and_invalid_login(users):
    at = _app(users).run()
    assert not at.exception
    at.text_input[0].input("stud1")
    at.text_input[1].input("wrong-password-1")
    at.button[0].click().run()
    assert any("Invalid username or password" in e.value for e in at.error)


@pytest.mark.parametrize("page", [p.name for p in PAGES])
def test_every_page_renders_for_super_admin(users, page):
    from pmp.services import auth

    _, tok = auth.login("root", users["pw"])
    at = _app(users)
    at.session_state["token"] = tok
    at.run()
    at.switch_page(f"views/{page}").run()
    assert not at.exception, [e.value for e in at.exception]


@pytest.mark.parametrize("page", ["01_dashboard.py", "07_question_bank.py", "08_mock_exams.py", "15_profile.py"])
def test_student_pages_render(users, page):
    from pmp.services import auth

    _, tok = auth.login("stud1", users["pw"])
    at = _app(users)
    at.session_state["token"] = tok
    at.run()
    at.switch_page(f"views/{page}").run()
    assert not at.exception, [e.value for e in at.exception]


def test_app_explains_missing_package_instead_of_crashing(tmp_path):
    """A deployment where src/ did not upload must show which files are missing, not a ModuleNotFoundError."""
    import shutil

    from streamlit.testing.v1 import AppTest

    repo = tmp_path / "pmp"  # same folder name Streamlit Cloud used for the repo
    repo.mkdir()
    shutil.copy(ROOT / "app.py", repo / "app.py")
    shutil.copy(ROOT / "requirements.txt", repo / "requirements.txt")
    at = AppTest.from_file(str(repo / "app.py"), default_timeout=30).run()
    assert not at.exception
    assert any("was not found in this deployment" in e.value for e in at.error)
    assert any("src/pmp/config.py" in m.value for m in at.markdown)


def test_student_blocked_from_admin_page(users):
    from streamlit.testing.v1 import AppTest

    from pmp.services import auth

    _, tok = auth.login("stud1", users["pw"])
    # Layer 1: the admin page is not even registered in a student's navigation
    at = _app(users)
    at.session_state["token"] = tok
    at.run()
    with pytest.raises(ValueError, match="Could not find a navigation page"):
        at.switch_page("views/16_admin.py")
    # Layer 2: if the page script is run directly, its own server-side guard refuses the student
    direct = AppTest.from_file(str(ROOT / "views" / "16_admin.py"), default_timeout=60)
    direct.session_state["token"] = tok
    direct.run()
    assert not direct.exception
    assert any("do not have access" in e.value for e in direct.error)
    assert not direct.dataframe  # no admin data rendered


@pytest.mark.parametrize("raw", ["  postgresql://u:p@h/db ", "'postgresql://u:p@h/db'", "psql 'postgresql://u:p@h/db'"])
def test_database_url_tolerates_copy_paste_extras(monkeypatch, raw):
    from pmp.config import get_settings

    monkeypatch.setenv("DATABASE_URL", raw)
    assert get_settings().database_url == "postgresql+psycopg://u:p@h/db"


@pytest.mark.parametrize("url,expected", [
    ("postgresql+psycopg://USER:PASSWORD@HOST:5432/DB?sslmode=require", "example text"),
    ("postgresql+psycopg://bob:s3cretpw@no-such-host.invalid:5432/db", "was not found"),
    ("postgresql+psycopg://bob:s3cretpw@127.0.0.1:1/db", "did not answer"),
])
def test_database_errors_are_explained_without_leaking_credentials(url, expected):
    """Real failed connection attempts, not mocked messages."""
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError

    from pmp.db import explain_db_error

    with pytest.raises(OperationalError) as err:
        create_engine(url, connect_args={"connect_timeout": 5}).connect()
    text = explain_db_error(err.value, url)
    assert expected in text
    for private in ("bob", "s3cretpw", "no-such-host", "127.0.0.1"):
        assert private not in text


def test_corrected_database_url_is_used_without_restart(tmp_path, monkeypatch):
    """Regression: the app kept the first, broken connection after DATABASE_URL was corrected."""
    import streamlit as st

    from pmp import db as dbm

    st.cache_resource.clear()
    monkeypatch.setenv("ADMIN_BOOTSTRAP_TOKEN", "test-bootstrap-token")
    monkeypatch.setenv("DATABASE_URL", "postgresql://USER:PASSWORD@HOST/DBNAME")
    # Start as a fresh server process does: no connection made yet
    if dbm._engine is not None:
        dbm._engine.dispose()
    monkeypatch.setattr(dbm, "_engine", None)
    at = _app(None).run()
    assert "example text" in at.error[0].value

    good = f"sqlite:///{(tmp_path / 'good.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", good)
    at = _app(None).run()
    assert not at.exception and not at.error
    assert (tmp_path / "good.db").exists()
    dbm._engine.dispose()
    st.cache_resource.clear()


def test_seeded_content_fits_column_limits(users):
    """Postgres rejects over-long text; SQLite silently accepts it, so check the limits explicitly."""
    from sqlalchemy import String, func, select

    from pmp import db as dbm
    from pmp.services.auth import AuthError, login

    with pytest.raises(AuthError):
        login("x" * 500, "wrong")
    too_long = []
    with dbm.get_engine().connect() as c:
        for t in dbm.Base.metadata.sorted_tables:
            for col in t.columns:
                if isinstance(col.type, String) and col.type.length:
                    longest = c.execute(select(func.max(func.length(col)))).scalar() or 0
                    if longest > col.type.length:
                        too_long.append(f"{t.name}.{col.name}: {longest} > {col.type.length}")
    assert not too_long


def test_existing_short_columns_are_widened_but_never_shortened():
    from sqlalchemy import String

    from pmp import db as dbm
    from pmp import models  # noqa: F401

    class FakeInspector:
        def get_columns(self, table):
            if table == "sources":
                return [{"name": "reliability", "type": String(30)}, {"name": "import_status", "type": String(40)},
                        {"name": "name", "type": String(999)}]
            return []

    assert dbm.widen_statements(FakeInspector()) == [
        'ALTER TABLE "sources" ALTER COLUMN "reliability" TYPE VARCHAR(200)',
        'ALTER TABLE "sources" ALTER COLUMN "import_status" TYPE VARCHAR(200)',
    ]


def test_table_errors_are_not_blamed_on_the_url():
    from sqlalchemy.exc import DataError

    from pmp.db import explain_db_error

    msg = explain_db_error(DataError("INSERT", {}, Exception("value too long")), "postgresql+psycopg://u:p@h/d")
    assert "DATABASE_URL is working" in msg
