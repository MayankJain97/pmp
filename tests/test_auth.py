from datetime import timedelta

import pytest
from sqlalchemy import select


def test_password_hashing_is_argon2id_and_not_plaintext(users):
    from pmp.db import session_scope
    from pmp.models import User

    with session_scope() as s:
        h = s.scalar(select(User.password_hash).where(User.username == "stud1"))
    assert h.startswith("$argon2id$")
    assert users["pw"] not in h


def test_bootstrap_super_admin_requires_token_and_empty_db(db):
    from pmp.services import auth

    with pytest.raises(auth.AuthError):
        auth.bootstrap_super_admin("wrong", "boss", "Str0ngPassw0rd!")
    u = auth.bootstrap_super_admin("test-bootstrap-token", "boss", "Str0ngPassw0rd!")
    assert u.role == "super_admin"
    with pytest.raises(auth.AuthError):  # second bootstrap refused
        auth.bootstrap_super_admin("test-bootstrap-token", "boss2", "Str0ngPassw0rd!")


def test_no_default_credentials(db):
    from pmp.services import auth

    assert auth.user_count() == 0
    with pytest.raises(auth.AuthError):
        auth.login("admin", "admin")


def test_login_success_and_invalid(users):
    from pmp.services import auth

    u, tok = auth.login("stud1", users["pw"])
    assert u.username == "stud1" and tok
    assert auth.validate_session(tok).id == u.id
    with pytest.raises(auth.AuthError, match="Invalid username or password"):
        auth.login("stud1", "wrong-password-1")
    with pytest.raises(auth.AuthError, match="Invalid username or password"):
        auth.login("nobody", "whatever123")


def test_rate_limit_locks_after_failed_attempts(users):
    from pmp.services import auth

    for _ in range(5):
        with pytest.raises(auth.AuthError):
            auth.login("stud2", "bad-password-1")
    with pytest.raises(auth.AuthError, match="Too many failed attempts"):
        auth.login("stud2", users["pw"])  # correct password still blocked during lockout


def test_password_policy(db):
    from pmp.services import auth

    with pytest.raises(auth.AuthError):
        auth.create_user_unchecked("weak", "short1", "student")
    with pytest.raises(auth.AuthError):
        auth.create_user_unchecked("weak2", "weak2abcdefg1", "student")  # contains username


def test_logout_revokes_session(users):
    from pmp.services import auth

    _, tok = auth.login("stud1", users["pw"])
    auth.logout(tok)
    assert auth.validate_session(tok) is None


def test_session_idle_and_absolute_expiry(users):
    from pmp.db import session_scope
    from pmp.models import UserSession, utcnow
    from pmp.security import token_hash
    from pmp.services import auth

    _, tok = auth.login("stud1", users["pw"])
    with session_scope() as s:
        sess = s.scalar(select(UserSession).where(UserSession.token_hash == token_hash(tok)))
        sess.last_seen = utcnow() - timedelta(minutes=31)
    assert auth.validate_session(tok) is None  # idle timeout

    _, tok2 = auth.login("stud1", users["pw"])
    with session_scope() as s:
        sess = s.scalar(select(UserSession).where(UserSession.token_hash == token_hash(tok2)))
        sess.expires_at = utcnow() - timedelta(seconds=1)
    assert auth.validate_session(tok2) is None  # absolute expiry


def test_password_reset_flow(users):
    from pmp.services import auth

    code = auth.issue_reset_token(users["admin"], users["s1"].id)
    auth.reset_password("stud1", code, "N3wPassword!!x")
    with pytest.raises(auth.AuthError):
        auth.reset_password("stud1", code, "An0therPass!!x")  # one-time use
    auth.login("stud1", "N3wPassword!!x")
    with pytest.raises(auth.AuthError):
        auth.login("stud1", users["pw"])


def test_reset_token_cannot_be_used_for_other_user(users):
    from pmp.services import auth

    code = auth.issue_reset_token(users["admin"], users["s1"].id)
    with pytest.raises(auth.AuthError):
        auth.reset_password("stud2", code, "N3wPassword!!x")


def test_disabled_account_cannot_login(users):
    from pmp.services import auth

    auth.set_active(users["admin"], users["s2"].id, False)
    with pytest.raises(auth.AuthError, match="disabled"):
        auth.login("stud2", users["pw"])


def test_change_password_revokes_sessions(users):
    from pmp.services import auth

    _, tok = auth.login("stud1", users["pw"])
    auth.change_password(users["s1"].id, users["pw"], "Brand-new-pass-9")
    assert auth.validate_session(tok) is None
