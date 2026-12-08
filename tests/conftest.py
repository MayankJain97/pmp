import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """Fresh SQLite database per test, seeded with shipped content."""
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("ADMIN_BOOTSTRAP_TOKEN", "test-bootstrap-token")
    from pmp import db as dbm
    from pmp.services import content

    dbm.reset_engine(url)
    content._syllabus_tree.cache_clear()
    dbm.init_db()
    content.seed_all()
    yield url
    content._syllabus_tree.cache_clear()


@pytest.fixture()
def users(db):
    from pmp.services.auth import create_user_unchecked

    pw = "Str0ngPassw0rd!"
    return {
        "super": create_user_unchecked("root", pw, "super_admin", "Root Admin"),
        "admin": create_user_unchecked("adm", pw, "admin", "Admin"),
        "editor": create_user_unchecked("editor", pw, "instructor", "Editor"),
        "s1": create_user_unchecked("stud1", pw, "student", "Student One"),
        "s2": create_user_unchecked("stud2", pw, "student", "Student Two"),
        "aud": create_user_unchecked("aud", pw, "auditor", "Auditor"),
        "pw": pw,
    }
