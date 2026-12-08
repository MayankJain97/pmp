"""Role-based access control. Checked server-side in every service call."""
from __future__ import annotations

ROLES: dict[str, str] = {
    "super_admin": "Super Admin",
    "admin": "Admin",
    "instructor": "Instructor / Editor",
    "student": "Student",
    "auditor": "Read-only Auditor",
}

STUDENT = {
    "learn.view", "questions.practice", "mock.take", "notes.own", "bookmarks.own",
    "progress.own", "planner.own", "flashcards.own",
}

PERMISSIONS: dict[str, set[str]] = {
    "student": STUDENT,
    "instructor": STUDENT | {
        "content.edit", "questions.create", "questions.review", "books.manage", "sources.view",
    },
    "admin": STUDENT | {
        "content.edit", "questions.create", "questions.review", "questions.approve",
        "books.manage", "sources.view", "sources.manage", "users.manage_students",
        "analytics.view", "analytics.user_level", "analytics.export", "updates.propose",
        "imports.run",
    },
    "auditor": {"learn.view", "analytics.view", "audit.view", "sources.view"},
    "super_admin": set(),  # filled below: everything
}

ALL_PERMISSIONS = set().union(*PERMISSIONS.values()) | {
    "users.manage_all", "users.create_admin", "updates.approve", "audit.view", "settings.manage",
}
PERMISSIONS["super_admin"] = set(ALL_PERMISSIONS)


class PermissionDenied(Exception):
    pass


def has_perm(role: str | None, perm: str) -> bool:
    return bool(role) and perm in PERMISSIONS.get(role, set())


def require(user, perm: str) -> None:
    """Raise unless the user (dict or object with .role and .is_active) holds perm."""
    if user is None:
        raise PermissionDenied("Not signed in")
    role = user["role"] if isinstance(user, dict) else user.role
    active = user.get("is_active", True) if isinstance(user, dict) else user.is_active
    if not active or not has_perm(role, perm):
        raise PermissionDenied(f"Missing permission: {perm}")


def can_manage_user(actor_role: str, target_role: str) -> bool:
    if actor_role == "super_admin":
        return True
    if actor_role == "admin":
        return target_role in {"student", "instructor", "auditor"}
    return False
