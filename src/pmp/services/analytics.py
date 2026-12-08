"""Analytics for the user's own progress and for authorised administrators.

'Approximate active time' is derived from gaps between recorded interactions
(gaps over IDLE_GAP minutes are not counted). It is NOT verified attention or learning time.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import func, select

from ..db import session_scope
from ..models import (
    ActivityEvent,
    AuditLog,
    MockAttempt,
    Progress,
    Question,
    QuestionAttempt,
    User,
    utcnow,
)
from ..rbac import require
from .audit import track

IDLE_GAP = 5  # minutes
ACTIVE_TIME_LABEL = "Approximate active time (estimated from interaction gaps; not verified study time)"


def approx_active_minutes(times: list[datetime]) -> float:
    if not times:
        return 0.0
    times = sorted(times)
    total = 0.0
    for a, b in zip(times, times[1:]):
        gap = (b - a).total_seconds() / 60
        if gap <= IDLE_GAP:
            total += gap
    return round(total, 1)


def log_page_view(user_id: int, module: str) -> None:
    with session_scope() as s:
        track(s, user_id, "page_view", module)


def mark_lesson(user_id: int, slug: str, status: str) -> None:
    with session_scope() as s:
        p = s.scalar(select(Progress).where(Progress.user_id == user_id, Progress.lesson_slug == slug))
        if not p:
            p = Progress(user_id=user_id, lesson_slug=slug, status=status)
            s.add(p)
        elif p.status != "completed":
            p.status = status
        p.updated_at = utcnow()
        track(s, user_id, "lesson_" + status, "learning", lesson=slug)


def lesson_progress(user_id: int) -> dict[str, str]:
    with session_scope() as s:
        return dict(s.execute(select(Progress.lesson_slug, Progress.status).where(Progress.user_id == user_id)).all())


def user_summary(user_id: int) -> dict:
    with session_scope() as s:
        att = s.execute(select(QuestionAttempt.is_correct, QuestionAttempt.at, QuestionAttempt.seconds, Question.domain_code)
                        .join(Question, Question.id == QuestionAttempt.question_id)
                        .where(QuestionAttempt.user_id == user_id)).all()
        ev_times = s.scalars(select(ActivityEvent.at).where(ActivityEvent.user_id == user_id)).all()
        mocks = s.execute(select(MockAttempt.score_pct, MockAttempt.submitted_at)
                          .where(MockAttempt.user_id == user_id, MockAttempt.submitted_at.is_not(None))
                          .order_by(MockAttempt.submitted_at)).all()
        lessons_done = s.scalar(select(func.count(Progress.id)).where(Progress.user_id == user_id,
                                                                      Progress.status == "completed")) or 0
        recent = s.execute(select(ActivityEvent.event_type, ActivityEvent.module, ActivityEvent.at, ActivityEvent.detail)
                           .where(ActivityEvent.user_id == user_id, ActivityEvent.event_type != "page_view")
                           .order_by(ActivityEvent.at.desc()).limit(8)).all()
    n = len(att)
    correct = sum(1 for a in att if a[0])
    dom = {}
    for ok, _, _, d in att:
        c, t = dom.get(d, (0, 0))
        dom[d] = (c + int(ok), t + 1)
    week_start = date.today() - timedelta(days=date.today().weekday())
    by_day: dict[date, list] = {}
    for t in ev_times:
        by_day.setdefault(t.date(), []).append(t)
    daily_minutes = {d: approx_active_minutes(ts) for d, ts in by_day.items()}
    return {
        "attempted": n, "correct": correct, "accuracy": round(100 * correct / n, 1) if n else None,
        "domain_accuracy": {d: round(100 * c / t, 1) for d, (c, t) in dom.items()},
        "domain_attempts": {d: t for d, (c, t) in dom.items()},
        "approx_minutes_total": round(sum(daily_minutes.values()), 1),
        "approx_minutes_week": round(sum(m for d, m in daily_minutes.items() if d >= week_start), 1),
        "daily_minutes": daily_minutes,
        "mock_scores": [{"score": m[0], "at": m[1]} for m in mocks],
        "lessons_completed": lessons_done,
        "recent": [{"event": r[0], "module": r[1], "at": r[2], "detail": r[3]} for r in recent],
        "attempts_by_day": pd.Series([a[1].date() for a in att]).value_counts().to_dict() if att else {},
    }


# ---------------------------------------------------------------- admin
def admin_overview(actor, start: date, end: date, role: str | None = None, user_id: int | None = None,
                   event_type: str | None = None) -> dict:
    require(actor.as_dict(), "analytics.view")
    user_level = actor.role in {"super_admin", "admin"}  # auditors see aggregates only
    end_dt = datetime.combine(end, datetime.max.time())
    start_dt = datetime.combine(start, datetime.min.time())
    with session_scope() as s:
        users = s.scalars(select(User)).all()
        ustmt = [u for u in users if (not role or u.role == role) and (not user_id or u.id == user_id)]
        ids = [u.id for u in ustmt]
        ev_stmt = select(ActivityEvent).where(ActivityEvent.at.between(start_dt, end_dt), ActivityEvent.user_id.in_(ids))
        if event_type:
            ev_stmt = ev_stmt.where(ActivityEvent.event_type == event_type)
        events = s.scalars(ev_stmt).all()
        attempts = s.execute(select(QuestionAttempt.user_id, QuestionAttempt.is_correct, Question.domain_code)
                             .join(Question, Question.id == QuestionAttempt.question_id)
                             .where(QuestionAttempt.at.between(start_dt, end_dt), QuestionAttempt.user_id.in_(ids))).all()
        mocks = s.execute(select(MockAttempt.user_id, MockAttempt.score_pct)
                          .where(MockAttempt.submitted_at.between(start_dt, end_dt), MockAttempt.user_id.in_(ids))).all()
    ev = pd.DataFrame([{"user_id": e.user_id, "type": e.event_type, "module": e.module, "at": e.at} for e in events])
    now = utcnow()

    def active_since(days):
        if ev.empty:
            return 0
        return ev[ev["at"] >= now - timedelta(days=days)]["user_id"].nunique()

    per_user = []
    for u in ustmt:
        if actor.role != "super_admin" and not u.analytics_consent and u.id != actor.id:
            continue  # user opted out of individual-level visibility for admins
        ue = ev[ev["user_id"] == u.id] if not ev.empty else ev
        ua = [a for a in attempts if a[0] == u.id]
        um = [m[1] for m in mocks if m[0] == u.id and m[1] is not None]
        per_user.append({
            "user_id": u.id, "username": u.username, "role": u.role, "active": u.is_active,
            "logins_total": u.login_count, "last_login": u.last_login,
            "last_activity": ue["at"].max() if not ue.empty else None,
            "approx_active_min": approx_active_minutes(list(ue["at"])) if not ue.empty else 0,
            "lessons_opened": int((ue["type"] == "lesson_opened").sum()) if not ue.empty else 0,
            "lessons_completed": int((ue["type"] == "lesson_completed").sum()) if not ue.empty else 0,
            "questions": len(ua), "correct": sum(1 for a in ua if a[1]),
            "accuracy": round(100 * sum(1 for a in ua if a[1]) / len(ua), 1) if ua else None,
            "mocks": len(um), "avg_mock": round(sum(um) / len(um), 1) if um else None,
            "flashcards": int((ue["type"] == "flashcard_review").sum()) if not ue.empty else 0,
            "bookmarks": int((ue["type"] == "bookmark").sum()) if not ue.empty else 0,
            "downloads": int((ue["type"] == "download").sum()) if not ue.empty else 0,
            "imports": int((ue["type"] == "import").sum()) if not ue.empty else 0,
        })
    df = pd.DataFrame(per_user)
    out = {
        "user_level_allowed": user_level,
        "total_users": len(users), "active_accounts": sum(1 for u in users if u.is_active),
        "inactive_accounts": sum(1 for u in users if not u.is_active),
        "dau": active_since(1), "wau": active_since(7), "mau": active_since(30),
        "total_active_min": round(float(df["approx_active_min"].sum()), 1) if not df.empty else 0,
        "avg_active_min": round(float(df["approx_active_min"].mean()), 1) if not df.empty else 0,
        "modules": ev[ev["type"] == "page_view"]["module"].value_counts().to_dict() if not ev.empty else {},
        "domains": pd.Series([a[2] for a in attempts]).value_counts().to_dict() if attempts else {},
        "trend": ev.assign(day=ev["at"].dt.date).groupby("day")["user_id"].nunique().to_dict() if not ev.empty else {},
        "label": ACTIVE_TIME_LABEL,
    }
    out["per_user"] = df if user_level else pd.DataFrame()
    return out


def export_csv(actor, df: pd.DataFrame) -> bytes:
    require(actor.as_dict(), "analytics.export")
    with session_scope() as s:
        track(s, actor.id, "download", "admin", rows=len(df))
        s.add(AuditLog(actor_id=actor.id, action="analytics.export", target="per_user", detail={"rows": len(df)}))
    return df.to_csv(index=False).encode()


def audit_entries(actor, limit: int = 500) -> list[dict]:
    require(actor.as_dict(), "audit.view")
    with session_scope() as s:
        return [{"at": a.at, "actor": a.actor_id, "action": a.action, "target": a.target, "detail": a.detail}
                for a in s.scalars(select(AuditLog).order_by(AuditLog.at.desc()).limit(limit))]


def export_my_data(user_id: int) -> dict:
    """Personal data export (privacy control)."""
    with session_scope() as s:
        u = s.get(User, user_id)
        atts = s.scalars(select(QuestionAttempt).where(QuestionAttempt.user_id == user_id)).all()
        evs = s.scalars(select(ActivityEvent).where(ActivityEvent.user_id == user_id)).all()
        track(s, user_id, "download", "profile", what="personal_data")
        return {
            "profile": {"username": u.username, "full_name": u.full_name, "email": u.email, "role": u.role,
                        "created": str(u.created_at), "target_exam_date": str(u.target_exam_date)},
            "attempts": [{"question_id": a.question_id, "selected": a.selected, "correct": a.is_correct,
                          "seconds": a.seconds, "at": str(a.at)} for a in atts],
            "activity": [{"type": e.event_type, "module": e.module, "at": str(e.at)} for e in evs],
        }


def purge_activity(actor, older_than_days: int) -> int:
    """Data retention: delete activity events older than N days."""
    require(actor.as_dict(), "settings.manage")
    cutoff = utcnow() - timedelta(days=older_than_days)
    with session_scope() as s:
        rows = s.scalars(select(ActivityEvent).where(ActivityEvent.at < cutoff)).all()
        for r in rows:
            s.delete(r)
        s.add(AuditLog(actor_id=actor.id, action="retention.purge", target="activity_events",
                       detail={"older_than_days": older_than_days, "deleted": len(rows)}))
        return len(rows)
