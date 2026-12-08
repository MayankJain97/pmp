"""Password hashing (Argon2id), token generation and password policy."""
from __future__ import annotations

import hashlib
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_ph = PasswordHasher()  # argon2-cffi defaults to Argon2id


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _ph.check_needs_rehash(password_hash)
    except Exception:
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def password_problems(pw: str, username: str = "") -> list[str]:
    problems = []
    if len(pw) < 10:
        problems.append("at least 10 characters")
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        problems.append("both letters and numbers")
    if username and username.lower() in pw.lower():
        problems.append("must not contain the username")
    if pw.lower() in {"password123", "pmp1234567", "qwerty12345"}:
        problems.append("too common")
    return problems


USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,40}$")
