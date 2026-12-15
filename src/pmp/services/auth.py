"""Authentication: users, login with rate limiting, sessions, password reset.

All functions are UI-independent so they can be unit tested.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select

from ..config import get_settings
from ..db import session_scope
from ..models import LoginAttempt, PasswordResetToken, User, UserSession, utcnow
from ..rbac import ROLES, PermissionDenied, can_manage_user, require
from ..security import (
    USERNAME_RE,
    hash_password,
    needs_rehash,
    new_token,
    password_problems,
    token_hash,
    verify_password,
)
from .audit import audit, track


class AuthError(Exception):
    pass


@dataclass
class CurrentUser:
    id: int
    username: str
    full_name: str
    role: str
    is_active: bool
    must_change_password: bool
    onboarded: bool

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def _cu(u: User) -> CurrentUser:
    return CurrentUser(u.id, u.username, u.full_name or u.username, u.role, u.is_active,
                       u.must_change_password, u.onboarded)


def user_count() -> int:
    with session_scope() as s:
        return s.scalar(select(func.count(User.id))) or 0


def _validate_new_user(username: str, password: str, role: str) -> None:
    if not USERNAME_RE.match(username or ""):
        raise AuthError("Username must be 3-40 letters, numbers, dot, dash or underscore.")
    if role not in ROLES:
        raise AuthError("Unknown role.")
    probs = password_problems(password, username)
    if probs:
        raise AuthError("Password needs: " + ", ".join(probs))


def bootstrap_super_admin(token: str, username: str, password: str, full_name: str = "",
                          email: str | None = None) -> CurrentUser:
    """Create the first Super Admin. Only works while no users exist and with the configured token."""
    cfg = get_settings()
    if not cfg.bootstrap_token:
        raise AuthError("Web bootstrap is disabled. Set ADMIN_BOOTSTRAP_TOKEN or run scripts/create_admin.py.")
    if token != cfg.bootstrap_token:
        raise AuthError("Invalid bootstrap token.")
    if user_count() > 0:
        raise AuthError("An administrator already exists.")
    return create_user_unchecked(username, password, "super_admin", full_name, email, actor_id=None)


def create_user_unchecked(username: str, password: str, role: str, full_name: str = "",
                          email: str | None = None, actor_id: int | None = None,
                          must_change: bool = False) -> CurrentUser:
    _validate_new_user(username, password, role)
    with session_scope() as s:
        if s.scalar(select(User).where(func.lower(User.username) == username.lower())):
            raise AuthError("Username already taken.")
        if email and s.scalar(select(User).where(User.email == email)):
            raise AuthError("Email already registered.")
        u = User(username=username, password_hash=hash_password(password), role=role,
                 full_name=full_name, email=email or None, must_change_password=must_change)
        s.add(u)
        s.flush()
        audit(s, actor_id, "user.create", f"user:{u.id}", role=role)
        return _cu(u)


def create_user(actor: CurrentUser, username: str, password: str, role: str, full_name: str = "",
                email: str | None = None) -> CurrentUser:
    require(actor.as_dict(), "users.manage_students")
    if role in {"admin", "super_admin"}:
        require(actor.as_dict(), "users.create_admin")
    if not can_manage_user(actor.role, role):
        raise PermissionDenied("You cannot create users with this role.")
    return create_user_unchecked(username, password, role, full_name, email, actor.id, must_change=True)


def login(username: str, password: str) -> tuple[CurrentUser, str]:
    """Return (user, session_token). Raises AuthError with a generic message on failure."""
    cfg = get_settings()
    now = utcnow()
    # Failures are recorded and committed BEFORE the error is raised; raising inside the
    # session scope would roll the attempt back and silently disable the lockout.
    failure: AuthError | None = None
    with session_scope() as s:
        result = _login_tx(s, cfg, now, username, password)
        if isinstance(result, AuthError):
            failure = result
    if failure:
        raise failure
    return result


def _login_tx(s, cfg, now, username: str, password: str):
    """One login attempt inside an open session. Returns (user, token) or an AuthError to raise
    after commit, so that failed attempts are persisted."""
    window = now - timedelta(minutes=cfg.lockout_minutes)
    recent_fail = s.scalar(
        select(func.count(LoginAttempt.id)).where(
            func.lower(LoginAttempt.username) == (username or "").lower(),
            LoginAttempt.success.is_(False),
            LoginAttempt.at >= window,
        )
    ) or 0
    if recent_fail >= cfg.max_failed_logins:
        s.add(LoginAttempt(username=(username or "")[:60], success=False))
        return AuthError(f"Too many failed attempts. Try again in {cfg.lockout_minutes} minutes.")
    u = s.scalar(select(User).where(func.lower(User.username) == (username or "").lower()))
    ok = bool(u) and verify_password(u.password_hash, password or "")
    if not ok:
        s.add(LoginAttempt(username=(username or "")[:60], success=False))
        if u:
            u.failed_logins += 1
            audit(s, None, "auth.failed_login", f"user:{u.id}")
        return AuthError("Invalid username or password.")
    if not u.is_active:
        s.add(LoginAttempt(username=username[:60], success=False))
        return AuthError("This account is disabled. Contact an administrator.")
    if needs_rehash(u.password_hash):
        u.password_hash = hash_password(password)
    s.add(LoginAttempt(username=username, success=True))
    u.failed_logins = 0
    u.login_count += 1
    u.last_login = now
    token = new_token()
    s.add(UserSession(user_id=u.id, token_hash=token_hash(token), created_at=now, last_seen=now,
                      expires_at=now + timedelta(minutes=cfg.session_max_minutes)))
    track(s, u.id, "login", "auth")
    return _cu(u), token


def login_oidc(email: str) -> tuple[CurrentUser, str]:
    """Sign in a pre-registered user who authenticated with the configured OIDC provider."""
    cfg = get_settings()
    now = utcnow()
    with session_scope() as s:
        u = s.scalar(select(User).where(func.lower(User.email) == (email or "").lower()))
        if not u or not u.is_active:
            raise AuthError("No active portal account is linked to this email.")
        u.login_count += 1
        u.last_login = now
        token = new_token()
        s.add(UserSession(user_id=u.id, token_hash=token_hash(token), created_at=now, last_seen=now,
                          expires_at=now + timedelta(minutes=cfg.session_max_minutes)))
        track(s, u.id, "login", "auth", method="oidc")
        return _cu(u), token


def validate_session(token: str | None) -> CurrentUser | None:
    """Return the user for a live session; enforce idle and absolute expiry."""
    if not token:
        return None
    cfg = get_settings()
    now = utcnow()
    with session_scope() as s:
        sess = s.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
        if not sess or sess.revoked or sess.expires_at < now:
            return None
        if now - sess.last_seen > timedelta(minutes=cfg.session_idle_minutes):
            sess.revoked = True
            return None
        u = s.get(User, sess.user_id)
        if not u or not u.is_active:
            sess.revoked = True
            return None
        sess.last_seen = now
        return _cu(u)


def logout(token: str | None) -> None:
    if not token:
        return
    with session_scope() as s:
        sess = s.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
        if sess:
            sess.revoked = True
            track(s, sess.user_id, "logout", "auth")


def change_password(user_id: int, old: str, new: str) -> None:
    with session_scope() as s:
        u = s.get(User, user_id)
        if not u or not verify_password(u.password_hash, old):
            raise AuthError("Current password is incorrect.")
        probs = password_problems(new, u.username)
        if probs:
            raise AuthError("Password needs: " + ", ".join(probs))
        u.password_hash = hash_password(new)
        u.must_change_password = False
        for sess in s.scalars(select(UserSession).where(UserSession.user_id == u.id)):
            sess.revoked = True
        audit(s, u.id, "auth.password_changed", f"user:{u.id}")


def issue_reset_token(actor: CurrentUser, target_user_id: int, minutes: int = 60) -> str:
    """Admin issues a one-time reset code to hand to the user out of band."""
    with session_scope() as s:
        target = s.get(User, target_user_id)
        if not target:
            raise AuthError("User not found.")
        require(actor.as_dict(), "users.manage_students")
        if not can_manage_user(actor.role, target.role):
            raise PermissionDenied("You cannot reset this user's password.")
        token = new_token()
        s.add(PasswordResetToken(user_id=target.id, token_hash=token_hash(token),
                                 expires_at=utcnow() + timedelta(minutes=minutes), created_by=actor.id))
        audit(s, actor.id, "auth.reset_issued", f"user:{target.id}")
        return token


def reset_password(username: str, token: str, new: str) -> None:
    with session_scope() as s:
        u = s.scalar(select(User).where(func.lower(User.username) == (username or "").lower()))
        rec = s.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash(token or "")))
        if not u or not rec or rec.user_id != u.id or rec.used or rec.expires_at < utcnow():
            raise AuthError("Reset code is invalid or expired.")
        probs = password_problems(new, u.username)
        if probs:
            raise AuthError("Password needs: " + ", ".join(probs))
        u.password_hash = hash_password(new)
        u.must_change_password = False
        rec.used = True
        for sess in s.scalars(select(UserSession).where(UserSession.user_id == u.id)):
            sess.revoked = True
        audit(s, None, "auth.password_reset", f"user:{u.id}")


def set_active(actor: CurrentUser, target_user_id: int, active: bool) -> None:
    with session_scope() as s:
        t = s.get(User, target_user_id)
        if not t:
            raise AuthError("User not found.")
        require(actor.as_dict(), "users.manage_students")
        if not can_manage_user(actor.role, t.role) or t.id == actor.id:
            raise PermissionDenied("You cannot change this account.")
        t.is_active = active
        if not active:
            for sess in s.scalars(select(UserSession).where(UserSession.user_id == t.id)):
                sess.revoked = True
        audit(s, actor.id, "user.enable" if active else "user.disable", f"user:{t.id}")


def set_role(actor: CurrentUser, target_user_id: int, role: str) -> None:
    require(actor.as_dict(), "users.manage_all")
    if role not in ROLES:
        raise AuthError("Unknown role.")
    with session_scope() as s:
        t = s.get(User, target_user_id)
        if not t or t.id == actor.id:
            raise PermissionDenied("You cannot change this account's role.")
        old = t.role
        t.role = role
        audit(s, actor.id, "user.role_change", f"user:{t.id}", old=old, new=role)


def delete_user(actor: CurrentUser, target_user_id: int) -> None:
    """Permanently delete a user and their personal records (cascade). Super Admin only; audited."""
    require(actor.as_dict(), "users.manage_all")
    with session_scope() as s:
        t = s.get(User, target_user_id)
        if not t or t.id == actor.id:
            raise PermissionDenied("You cannot delete this account.")
        name = t.username
        s.delete(t)
        audit(s, actor.id, "user.delete", f"user:{target_user_id}", username=name)


def list_users(actor: CurrentUser) -> list[dict]:
    require(actor.as_dict(), "users.manage_students")
    with session_scope() as s:
        rows = s.scalars(select(User).order_by(User.created_at)).all()
        out = []
        for u in rows:
            if actor.role != "super_admin" and not can_manage_user(actor.role, u.role) and u.id != actor.id:
                continue
            out.append({"id": u.id, "username": u.username, "full_name": u.full_name, "email": u.email,
                        "role": u.role, "active": u.is_active, "logins": u.login_count,
                        "last_login": u.last_login, "created": u.created_at})
        return out
