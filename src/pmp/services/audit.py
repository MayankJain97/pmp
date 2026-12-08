from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import ActivityEvent, AuditLog


def audit(s: Session, actor_id: int | None, action: str, target: str = "", **detail) -> None:
    s.add(AuditLog(actor_id=actor_id, action=action, target=target, detail=detail))


def track(s: Session, user_id: int, event_type: str, module: str = "", **detail) -> None:
    """Record a user activity event (used for the user's own progress and admin analytics)."""
    s.add(ActivityEvent(user_id=user_id, event_type=event_type, module=module, detail=detail))
