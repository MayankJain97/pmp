"""Load shipped content (syllabus, lessons, questions, sources, formulas) into the database.

Seeding is idempotent: existing rows are left alone, so admin edits are preserved.
"""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache

from sqlalchemy import select

from ..config import DATA_DIR
from ..db import session_scope
from ..models import (
    Domain,
    Enabler,
    Flashcard,
    Lesson,
    MockExam,
    Question,
    Source,
    SyllabusVersion,
    Task,
)

DEFAULT_SYLLABUS = "ECO-2026-07"


def _read(rel: str):
    return json.loads((DATA_DIR / rel).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def formulas() -> list[dict]:
    return _read("formulas.json")


def load_syllabus(s, rel: str, status: str) -> SyllabusVersion:
    data = _read(rel)
    v = s.scalar(select(SyllabusVersion).where(SyllabusVersion.code == data["code"]))
    if v:
        return v
    v = SyllabusVersion(code=data["code"], title=data["title"],
                        effective_date=date.fromisoformat(data["effective_date"]),
                        status=data.get("status", status), source=data["source"],
                        exam_format=data.get("exam_format", {}))
    s.add(v)
    s.flush()
    for d in data["domains"]:
        dom = Domain(version_id=v.id, code=d["code"], name=d["name"], weight=d["weight"])
        s.add(dom)
        s.flush()
        for t in d["tasks"]:
            tc = f"{d['code']}.T{t['number']}"
            task = Task(domain_id=dom.id, code=tc, number=t["number"], title=t["title"])
            s.add(task)
            s.flush()
            for i, e in enumerate(t["enablers"], 1):
                s.add(Enabler(task_id=task.id, code=f"{tc}.E{i}", number=i, text=e))
    return v


def question_from_dict(q: dict, source_type: str = "original", attribution: str = "",
                       status: str = "draft") -> Question:
    opts = q["options"]
    if isinstance(opts, dict):
        opts = [{"key": k, "text": v} for k, v in opts.items()]
    task = q["task_code"]
    return Question(
        qid=q["qid"], stem=q["stem"], scenario=q.get("scenario", ""),
        qtype=q.get("qtype") or ("multi" if len(q["correct"]) > 1 else "single"),
        options=opts, correct=list(q["correct"]), explanation=q["explanation"],
        option_explanations=q.get("why_wrong", q.get("option_explanations", {})),
        domain_code=task.split(".")[0], task_code=task, enabler_code=q.get("enabler_code", ""),
        topic=q.get("topic", ""), difficulty=q.get("difficulty", "medium"),
        category=q.get("category", "situational"), approach=q.get("approach", "predictive"),
        est_seconds=int(q.get("est_seconds", 75)), source_type=source_type,
        source_attribution=attribution or q.get("source_attribution", ""),
        book_ref=q.get("book_ref", {}), review_status=q.get("review_status", status),
    )


def seed_all() -> dict:
    counts = {"lessons": 0, "questions": 0, "sources": 0, "flashcards": 0, "mocks": 0}
    with session_scope() as s:
        load_syllabus(s, "syllabus/eco_2021_01.json", "archived")
        v = load_syllabus(s, "syllabus/eco_2026_07.json", "published")
        v.status = "published"

        for f in ["d1_people.json", "d2_process.json", "d3_business.json"]:
            for les in _read(f"lessons/{f}"):
                if s.scalar(select(Lesson).where(Lesson.slug == les["slug"])):
                    continue
                body = {k: v_ for k, v_ in les.items() if k not in {"slug", "title", "task_code"}}
                s.add(Lesson(slug=les["slug"], task_code=les["task_code"], title=les["title"], body=body))
                counts["lessons"] += 1

        for bf in sorted((DATA_DIR / "questions").glob("batch_*.json")):
            batch = json.loads(bf.read_text(encoding="utf-8"))
            for q in batch["questions"]:
                if s.scalar(select(Question).where(Question.qid == q["qid"])):
                    continue
                s.add(question_from_dict(q, "original", f"Original - {batch.get('author', 'PMP Mastery')} ({batch['batch']})"))
                counts["questions"] += 1

        for src in _read("sources.json"):
            if s.scalar(select(Source).where(Source.name == src["name"])):
                continue
            src = dict(src)
            src["date_checked"] = date.fromisoformat(src["date_checked"]) if src.get("date_checked") else None
            s.add(Source(**src))
            counts["sources"] += 1

        # Flashcards derived from lesson terminology and formulas (original wording)
        if not s.scalar(select(Flashcard).where(Flashcard.owner_id.is_(None)).limit(1)):
            for f in ["d1_people.json", "d2_process.json", "d3_business.json"]:
                for les in _read(f"lessons/{f}"):
                    for term, meaning in les.get("terms", {}).items():
                        s.add(Flashcard(front=term, back=meaning, deck="Terminology",
                                        task_code=les["task_code"], source=f"Lesson {les['task_code']}"))
                        counts["flashcards"] += 1
                    for trap in les.get("traps", [])[:1]:
                        s.add(Flashcard(front=f"Exam trap - {les['title']}", back=trap, deck="Exam traps",
                                        task_code=les["task_code"], source=f"Lesson {les['task_code']}"))
                        counts["flashcards"] += 1
            for fm in formulas():
                s.add(Flashcard(front=fm["name"], back=f"{fm['expr']}\n\n{fm['when']}", deck="Formulas",
                                task_code=fm["task_code"], source="Formula Lab"))
                counts["flashcards"] += 1

        # Mirror the code-defined RBAC matrix into roles/permissions tables (read-only reference for reporting)
        from ..models import Permission, Role
        from ..rbac import PERMISSIONS, ROLES

        if not s.scalar(select(Role).limit(1)):
            for code, label in ROLES.items():
                r = Role(name=code, description=label)
                s.add(r)
                s.flush()
                for p in sorted(PERMISSIONS[code]):
                    s.add(Permission(role_id=r.id, code=p))

        if not s.scalar(select(MockExam).limit(1)):
            fmt = v.exam_format
            s.add_all([
                MockExam(name="Full-length mock (PMI format)", kind="full",
                         num_questions=fmt.get("total_questions", 180), minutes=fmt.get("minutes", 240)),
                MockExam(name="Short practice exam (60 questions)", kind="short", num_questions=60, minutes=80),
                MockExam(name="Quick check (20 questions)", kind="mixed", num_questions=20, minutes=27),
                MockExam(name="People domain exam", kind="domain", num_questions=40, minutes=53, domain_code="D1"),
                MockExam(name="Process domain exam", kind="domain", num_questions=40, minutes=53, domain_code="D2"),
                MockExam(name="Business Environment domain exam", kind="domain", num_questions=40, minutes=53, domain_code="D3"),
                MockExam(name="Untimed mixed practice (30)", kind="mixed", num_questions=30, minutes=0, timed=False),
            ])
            counts["mocks"] = 7
    return counts


# ---------------------------------------------------------------- read helpers
def current_syllabus() -> dict:
    """The published syllabus as plain dicts, cached per process."""
    return _syllabus_tree(DEFAULT_SYLLABUS)


@lru_cache(maxsize=8)
def _syllabus_tree(code: str) -> dict:
    with session_scope() as s:
        v = s.scalar(select(SyllabusVersion).where(SyllabusVersion.code == code))
        if not v:
            return {}
        doms = s.scalars(select(Domain).where(Domain.version_id == v.id).order_by(Domain.code)).all()
        return {
            "code": v.code, "title": v.title, "effective_date": v.effective_date, "status": v.status,
            "source": v.source, "exam_format": v.exam_format,
            "domains": [{
                "code": d.code, "name": d.name, "weight": d.weight,
                "tasks": [{"code": t.code, "number": t.number, "title": t.title,
                           "enablers": [{"code": e.code, "text": e.text} for e in t.enablers]} for t in d.tasks],
            } for d in doms],
        }


def task_index() -> dict[str, dict]:
    out = {}
    for d in current_syllabus().get("domains", []):
        for t in d["tasks"]:
            out[t["code"]] = {**t, "domain_code": d["code"], "domain_name": d["name"]}
    return out


def lessons() -> list[dict]:
    with session_scope() as s:
        rows = s.scalars(select(Lesson).where(Lesson.status == "published")).all()
        out = [{"slug": l.slug, "task_code": l.task_code, "title": l.title, "body": l.body,
                "version": l.version, "updated_at": l.updated_at} for l in rows]
        return sorted(out, key=lambda x: _task_sort(x["task_code"]))


def _task_sort(code: str) -> tuple:
    d, t = code.split(".")
    return int(d[1:]), int(t[1:])
