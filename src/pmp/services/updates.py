"""Update Centre: proposals, human approval, publishing and rollback.

Nothing changes live content until a Super Admin approves it. Every decision is audited
and the previous version is kept so it can be rolled back.
"""
from __future__ import annotations

import hashlib
import urllib.request

from sqlalchemy import select

from ..db import session_scope
from ..models import ContentVersion, Lesson, Question, Source, SyllabusVersion, utcnow
from ..rbac import require
from .audit import audit
from .content import _syllabus_tree
from .syllabus import affected_by_tasks

ECO_URL = "https://www.pmi.org/-/media/pmi/documents/public/pdf/certifications/pmp/pmp-examination-content-outline.pdf"


def propose(actor, entity: str, ref: str, proposed: dict, summary: str, evidence: str) -> int:
    require(actor.as_dict(), "updates.propose")
    with session_scope() as s:
        previous, affected = {}, {}
        if entity == "lesson":
            les = s.scalar(select(Lesson).where(Lesson.slug == ref))
            if not les:
                raise ValueError("Unknown lesson")
            previous = {"title": les.title, "body": les.body, "version": les.version}
            affected = affected_by_tasks([les.task_code])
        elif entity == "source":
            src = s.scalar(select(Source).where(Source.name == ref))
            previous = {c.name: str(getattr(src, c.name)) for c in Source.__table__.columns} if src else {}
        elif entity == "syllabus":
            previous = {"current": "ECO-2026-07"}
            affected = affected_by_tasks(proposed.get("affected_tasks", []))
        last = s.scalar(select(ContentVersion).where(ContentVersion.entity == entity, ContentVersion.ref == ref)
                        .order_by(ContentVersion.version.desc()))
        cv = ContentVersion(entity=entity, ref=ref, version=(last.version + 1) if last else 1, previous=previous,
                            proposed=proposed, summary=summary, evidence=evidence, affected=affected,
                            created_by=actor.id)
        s.add(cv)
        s.flush()
        audit(s, actor.id, "update.proposed", f"{entity}:{ref}", version=cv.version)
        return cv.id


def pending() -> list[dict]:
    with session_scope() as s:
        return [_cv(c) for c in s.scalars(select(ContentVersion).order_by(ContentVersion.created_at.desc()))]


def _cv(c: ContentVersion) -> dict:
    return {c_.name: getattr(c, c_.name) for c_ in ContentVersion.__table__.columns}


def decide(actor, cv_id: int, approve: bool) -> None:
    require(actor.as_dict(), "updates.approve")
    with session_scope() as s:
        cv = s.get(ContentVersion, cv_id)
        if cv.status != "pending":
            raise ValueError("Already decided")
        if approve:
            _apply(s, cv.entity, cv.ref, cv.proposed)
        cv.status = "approved" if approve else "rejected"
        cv.decided_by, cv.decided_at = actor.id, utcnow()
        audit(s, actor.id, "update." + cv.status, f"{cv.entity}:{cv.ref}", version=cv.version)
    _syllabus_tree.cache_clear()


def rollback(actor, cv_id: int) -> None:
    require(actor.as_dict(), "updates.approve")
    with session_scope() as s:
        cv = s.get(ContentVersion, cv_id)
        if cv.status != "approved":
            raise ValueError("Only approved changes can be rolled back")
        if cv.entity == "lesson":
            _apply(s, "lesson", cv.ref, {"title": cv.previous["title"], "body": cv.previous["body"]})
        elif cv.entity == "source" and cv.previous:
            _apply(s, "source", cv.ref, {k: v for k, v in cv.previous.items() if k not in {"id", "date_checked"}})
        cv.status = "rolled_back"
        audit(s, actor.id, "update.rolled_back", f"{cv.entity}:{cv.ref}", version=cv.version)


def _apply(s, entity: str, ref: str, proposed: dict) -> None:
    if entity == "lesson":
        les = s.scalar(select(Lesson).where(Lesson.slug == ref))
        les.title = proposed.get("title", les.title)
        les.body = proposed.get("body", les.body)
        les.version += 1
        les.updated_at = utcnow()
    elif entity == "source":
        src = s.scalar(select(Source).where(Source.name == ref))
        if src:
            for k, v in proposed.items():
                if hasattr(src, k) and k not in {"id", "date_checked"}:
                    setattr(src, k, v)
    elif entity == "syllabus":
        code = proposed.get("publish_code")
        target = s.scalar(select(SyllabusVersion).where(SyllabusVersion.code == code)) if code else None
        if target:
            for v in s.scalars(select(SyllabusVersion).where(SyllabusVersion.status == "published")):
                v.status = "archived"
            target.status = "published"
            for qid in proposed.get("outdated_questions", []):
                q = s.scalar(select(Question).where(Question.qid == qid))
                if q:
                    q.review_status = "draft"


def check_pmi_eco(actor) -> dict:
    """Download PMI's public ECO PDF and compare its hash with the last recorded check.
    A change creates a pending syllabus proposal for human review; nothing is published automatically."""
    require(actor.as_dict(), "updates.propose")
    req = urllib.request.Request(ECO_URL, headers={"User-Agent": "PMP-Mastery-update-check/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    digest = hashlib.sha256(data).hexdigest()
    with session_scope() as s:
        last = s.scalar(select(ContentVersion).where(ContentVersion.entity == "eco_check")
                        .order_by(ContentVersion.created_at.desc()))
        prev = last.proposed.get("sha256") if last else None
        changed = prev is not None and prev != digest
        s.add(ContentVersion(entity="eco_check", ref=ECO_URL, version=(last.version + 1) if last else 1,
                             previous={"sha256": prev}, proposed={"sha256": digest, "bytes": len(data)},
                             summary="PMI ECO document changed since last check - review required" if changed
                             else ("Baseline recorded" if prev is None else "No change detected"),
                             evidence=ECO_URL, status="pending" if changed else "approved", created_by=actor.id,
                             decided_at=None if changed else utcnow()))
        audit(s, actor.id, "update.eco_check", ECO_URL, changed=changed)
    return {"sha256": digest, "previous": prev, "changed": changed, "bytes": len(data)}
