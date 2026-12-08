"""Syllabus versioning: compare versions, coverage checks, and change impact."""
from __future__ import annotations

from difflib import SequenceMatcher

from sqlalchemy import func, select

from ..db import session_scope
from ..models import Domain, Flashcard, Lesson, Question, SyllabusVersion
from .content import _syllabus_tree


def versions() -> list[dict]:
    with session_scope() as s:
        return [{"code": v.code, "title": v.title, "effective_date": v.effective_date, "status": v.status,
                 "source": v.source} for v in s.scalars(select(SyllabusVersion).order_by(SyllabusVersion.effective_date))]


def _norm(t: str) -> str:
    return " ".join(t.lower().replace("/", " ").replace(",", " ").split())


def compare(old_code: str, new_code: str, threshold: float = 0.55) -> dict:
    """Match tasks between versions by title similarity; report added, removed, modified, unchanged."""
    old, new = _syllabus_tree(old_code), _syllabus_tree(new_code)
    if not old or not new:
        return {}

    def flat(tree):
        return [{"code": t["code"], "title": t["title"], "domain": d["name"],
                 "enablers": [e["text"] for e in t["enablers"]]} for d in tree["domains"] for t in d["tasks"]]

    o, n = flat(old), flat(new)
    pairs, used = [], set()
    for nt in n:
        best, score = None, 0.0
        for i, ot in enumerate(o):
            if i in used:
                continue
            r = SequenceMatcher(None, _norm(ot["title"]), _norm(nt["title"])).ratio()
            if r > score:
                best, score = i, r
        if best is not None and score >= threshold:
            used.add(best)
            ot = o[best]
            status = "unchanged" if _norm(ot["title"]) == _norm(nt["title"]) and ot["domain"] == nt["domain"] else "modified"
            pairs.append({"status": status, "old": ot, "new": nt, "similarity": round(score, 2),
                          "moved_domain": ot["domain"] != nt["domain"]})
        else:
            pairs.append({"status": "added", "old": None, "new": nt, "similarity": round(score, 2), "moved_domain": False})
    for i, ot in enumerate(o):
        if i not in used:
            pairs.append({"status": "removed", "old": ot, "new": None, "similarity": 0, "moved_domain": False})
    weights = [{"domain": d["name"], "old": next((od["weight"] for od in old["domains"] if od["name"] == d["name"]), None),
                "new": d["weight"]} for d in new["domains"]]
    return {"old": old_code, "new": new_code, "tasks": pairs, "weights": weights}


def coverage(min_questions: int = 5) -> list[dict]:
    """Per-task coverage of the current syllabus. A task is 'covered' only if every check passes."""
    tree = _syllabus_tree("ECO-2026-07")
    with session_scope() as s:
        lesson_tasks = set(s.scalars(select(Lesson.task_code).where(Lesson.status == "published")))
        q_all = dict(s.execute(select(Question.task_code, func.count(Question.id)).group_by(Question.task_code)).all())
        q_appr = dict(s.execute(select(Question.task_code, func.count(Question.id))
                                .where(Question.review_status.in_(["approved", "published"]))
                                .group_by(Question.task_code)).all())
        fc = dict(s.execute(select(Flashcard.task_code, func.count(Flashcard.id)).group_by(Flashcard.task_code)).all())
    rows = []
    for d in tree.get("domains", []):
        for t in d["tasks"]:
            c = t["code"]
            checks = {
                "lesson": c in lesson_tasks,
                "enablers_mapped": len(t["enablers"]) > 0,
                "questions_any": q_all.get(c, 0) > 0,
                f"approved_questions>={min_questions}": q_appr.get(c, 0) >= min_questions,
                "flashcards": fc.get(c, 0) > 0,
            }
            rows.append({"task": c, "title": t["title"], "domain": d["name"], "enablers": len(t["enablers"]),
                         "questions": q_all.get(c, 0), "approved_questions": q_appr.get(c, 0),
                         "flashcards": fc.get(c, 0), **checks, "complete": all(checks.values())})
    return rows


def affected_by_tasks(task_codes: list[str]) -> dict:
    """Lessons and questions that reference given task codes (for update impact)."""
    with session_scope() as s:
        les = s.scalars(select(Lesson.slug).where(Lesson.task_code.in_(task_codes))).all()
        qs = s.scalars(select(Question.qid).where(Question.task_code.in_(task_codes))).all()
    return {"lessons": list(les), "questions": list(qs)}
