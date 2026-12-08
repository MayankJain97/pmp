"""Question bank: filtering, attempts, bookmarks, flags, review workflow, imports."""
from __future__ import annotations

import csv
import io
import json
import random
import re
from difflib import SequenceMatcher

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import case, func, select

from ..db import session_scope
from ..models import Bookmark, Question, QuestionAttempt, QuestionFlag
from ..rbac import require
from .audit import audit, track
from .content import question_from_dict, task_index

REVIEW_STATES = ["draft", "reviewed", "approved", "rejected", "published"]
APPROACHES = ["predictive", "agile", "hybrid"]
DIFFICULTIES = ["easy", "medium", "hard"]
MISTAKE_CATEGORIES = [
    "Conceptual misunderstanding", "Misreading the question", "Incorrect PMP mindset", "Calculation error",
    "Time pressure", "Wrong interpretation", "Changed a correct answer", "Knowledge gap",
]


def q_to_dict(q: Question) -> dict:
    return {c.name: getattr(q, c.name) for c in Question.__table__.columns}


def status_counts() -> dict:
    """Separate counts per review state. 'generated' = all original questions ever created."""
    with session_scope() as s:
        rows = dict(s.execute(select(Question.review_status, func.count(Question.id)).group_by(Question.review_status)).all())
        gen = s.scalar(select(func.count(Question.id)).where(Question.source_type == "original")) or 0
        imp = s.scalar(select(func.count(Question.id)).where(Question.source_type == "imported")) or 0
    out = {k: rows.get(k, 0) for k in REVIEW_STATES}
    out["generated"] = gen
    out["imported"] = imp
    out["target"] = 2000
    return out


def practice_pool_statuses(include_drafts: bool) -> list[str]:
    return ["approved", "published", "reviewed", "draft"] if include_drafts else ["approved", "published"]


def filter_questions(user_id: int, *, domains=None, tasks=None, difficulty=None, approach=None, qtypes=None,
                     categories=None, source_type=None, statuses=None, seen: str = "all", limit: int | None = None,
                     shuffle: bool = False) -> list[dict]:
    with session_scope() as s:
        stmt = select(Question)
        if domains:
            stmt = stmt.where(Question.domain_code.in_(domains))
        if tasks:
            stmt = stmt.where(Question.task_code.in_(tasks))
        if difficulty:
            stmt = stmt.where(Question.difficulty.in_(difficulty))
        if approach:
            stmt = stmt.where(Question.approach.in_(approach))
        if qtypes:
            stmt = stmt.where(Question.qtype.in_(qtypes))
        if categories:
            stmt = stmt.where(Question.category.in_(categories))
        if source_type:
            stmt = stmt.where(Question.source_type == source_type)
        if statuses:
            stmt = stmt.where(Question.review_status.in_(statuses))
        qs = s.scalars(stmt).all()
        attempts = s.execute(select(QuestionAttempt.question_id, QuestionAttempt.is_correct)
                             .where(QuestionAttempt.user_id == user_id)
                             .order_by(QuestionAttempt.at)).all()
        last = {}
        for qid, ok in attempts:
            last[qid] = ok
        bm = set(s.scalars(select(Bookmark.question_id).where(Bookmark.user_id == user_id)))
        out = []
        for q in qs:
            if seen == "unseen" and q.id in last:
                continue
            if seen == "attempted" and q.id not in last:
                continue
            if seen == "incorrect" and last.get(q.id, True):
                continue
            if seen == "bookmarked" and q.id not in bm:
                continue
            d = q_to_dict(q)
            d["bookmarked"] = q.id in bm
            d["last_correct"] = last.get(q.id)
            out.append(d)
    if shuffle:
        random.shuffle(out)
    return out[:limit] if limit else out


def weak_tasks(user_id: int, min_attempts: int = 2, top: int = 5) -> list[dict]:
    with session_scope() as s:
        rows = s.execute(
            select(Question.task_code, func.count(QuestionAttempt.id),
                   func.sum(case((QuestionAttempt.is_correct.is_(True), 1), else_=0)))
            .join(Question, Question.id == QuestionAttempt.question_id)
            .where(QuestionAttempt.user_id == user_id)
            .group_by(Question.task_code)
        ).all()
    idx = task_index()
    out = []
    for tc, n, correct in rows:
        correct = int(correct or 0)
        if n >= min_attempts:
            out.append({"task": tc, "title": idx.get(tc, {}).get("title", tc), "attempts": n,
                        "accuracy": round(100 * correct / n, 1)})
    return sorted(out, key=lambda r: r["accuracy"])[:top]


def adaptive_set(user_id: int, n: int, include_drafts: bool) -> list[dict]:
    """Weight unseen and weak-task questions higher."""
    pool = filter_questions(user_id, statuses=practice_pool_statuses(include_drafts))
    weak = {w["task"]: w["accuracy"] for w in weak_tasks(user_id, min_attempts=1, top=26)}
    weights = []
    for q in pool:
        w = 1.0
        if q["last_correct"] is None:
            w += 1.5
        elif q["last_correct"] is False:
            w += 2.5
        if q["task_code"] in weak:
            w += (100 - weak[q["task_code"]]) / 25
        weights.append(w)
    chosen, items = [], list(zip(pool, weights))
    while items and len(chosen) < n:
        pick = random.choices(range(len(items)), weights=[w for _, w in items])[0]
        chosen.append(items.pop(pick)[0])
    return chosen


def grade(q: dict, selected: list[str]) -> bool:
    return sorted(selected) == sorted(q["correct"])


def record_attempt(user_id: int, question_id: int, selected: list[str], seconds: float, confidence: str = "",
                   mode: str = "practice", mock_attempt_id: int | None = None) -> bool:
    with session_scope() as s:
        q = s.get(Question, question_id)
        ok = sorted(selected) == sorted(q.correct)
        s.add(QuestionAttempt(user_id=user_id, question_id=question_id, selected=selected, is_correct=ok,
                              seconds=round(seconds, 1), confidence=confidence, mode=mode,
                              mock_attempt_id=mock_attempt_id))
        track(s, user_id, "question_attempt", "questions", qid=q.qid, correct=ok, seconds=round(seconds, 1),
              domain=q.domain_code, task=q.task_code, mode=mode)
        return ok


def toggle_bookmark(user_id: int, question_id: int) -> bool:
    with session_scope() as s:
        b = s.scalar(select(Bookmark).where(Bookmark.user_id == user_id, Bookmark.question_id == question_id))
        if b:
            s.delete(b)
            return False
        s.add(Bookmark(user_id=user_id, question_id=question_id))
        track(s, user_id, "bookmark", "questions", question_id=question_id)
        return True


def flag_question(user_id: int, question_id: int, reason: str) -> None:
    with session_scope() as s:
        s.add(QuestionFlag(user_id=user_id, question_id=question_id, reason=reason[:1000]))
        q = s.get(Question, question_id)
        q.flagged_count += 1


def open_flags() -> list[dict]:
    with session_scope() as s:
        rows = s.execute(select(QuestionFlag, Question.qid).join(Question, Question.id == QuestionFlag.question_id)
                         .where(QuestionFlag.resolved.is_(False))).all()
        return [{"id": f.id, "qid": qid, "reason": f.reason, "at": f.at} for f, qid in rows]


def set_review_status(actor, question_id: int, status: str) -> None:
    if status not in REVIEW_STATES:
        raise ValueError("Unknown status")
    perm = "questions.approve" if status in {"approved", "published"} else "questions.review"
    require(actor.as_dict(), perm)
    with session_scope() as s:
        q = s.get(Question, question_id)
        old = q.review_status
        q.review_status = status
        q.reviewed_by = actor.id
        audit(s, actor.id, "question.review", q.qid, old=old, new=status)


# ---------------------------------------------------------------- mistakes
def mistakes(user_id: int) -> list[dict]:
    with session_scope() as s:
        rows = s.execute(select(QuestionAttempt, Question).join(Question, Question.id == QuestionAttempt.question_id)
                         .where(QuestionAttempt.user_id == user_id, QuestionAttempt.is_correct.is_(False))
                         .order_by(QuestionAttempt.at.desc())).all()
        return [{"attempt_id": a.id, "at": a.at, "selected": a.selected, "category": a.mistake_category,
                 "comment": a.mistake_comment, "seconds": a.seconds, "confidence": a.confidence,
                 "q": q_to_dict(q)} for a, q in rows]


def categorise_mistake(user_id: int, attempt_id: int, category: str, comment: str) -> None:
    with session_scope() as s:
        a = s.get(QuestionAttempt, attempt_id)
        if not a or a.user_id != user_id:  # ownership check
            raise PermissionError("Not your attempt")
        a.mistake_category = category
        a.mistake_comment = comment[:2000]


# ---------------------------------------------------------------- imports
class ImportedQuestion(BaseModel):
    qid: str = Field(min_length=3, max_length=40)
    stem: str = Field(min_length=15)
    options: dict[str, str]
    correct: list[str]
    explanation: str = Field(min_length=10)
    task_code: str
    difficulty: str = "medium"
    approach: str = "predictive"
    topic: str = ""
    category: str = "situational"
    scenario: str = ""
    why_wrong: dict[str, str] = {}
    est_seconds: int = 75

    @field_validator("options")
    @classmethod
    def _opts(cls, v):
        if len(v) < 2:
            raise ValueError("needs at least 2 options")
        return v

    @field_validator("difficulty")
    @classmethod
    def _diff(cls, v):
        if v not in DIFFICULTIES:
            raise ValueError(f"difficulty must be one of {DIFFICULTIES}")
        return v

    @field_validator("approach")
    @classmethod
    def _appr(cls, v):
        if v not in APPROACHES:
            raise ValueError(f"approach must be one of {APPROACHES}")
        return v


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower())


def parse_upload(name: str, raw: bytes) -> list[dict]:
    text = raw.decode("utf-8-sig")
    if name.lower().endswith(".jsonl"):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if name.lower().endswith(".json"):
        data = json.loads(text)
        return data["questions"] if isinstance(data, dict) and "questions" in data else data
    if name.lower().endswith(".csv"):
        rows = []
        for r in csv.DictReader(io.StringIO(text)):
            opts = {k[len("option_"):].upper(): v for k, v in r.items() if k.lower().startswith("option_") and v}
            rows.append({**{k: v for k, v in r.items() if not k.lower().startswith("option_")},
                         "options": opts, "correct": [c.strip().upper() for c in (r.get("correct") or "").split("|") if c.strip()]})
        return rows
    raise ValueError("Unsupported file type; use CSV, JSON or JSONL.")


def validate_import(rows: list[dict], similarity: float = 0.9) -> dict:
    valid, errors, dups = [], [], []
    tasks = task_index()
    with session_scope() as s:
        existing = [(q.qid, _norm(q.stem)) for q in s.scalars(select(Question))]
    existing_ids = {e[0] for e in existing}
    seen_stems: list[tuple[str, str]] = []
    for i, r in enumerate(rows, 1):
        try:
            m = ImportedQuestion(**r)
        except ValidationError as e:
            errors.append({"row": i, "qid": r.get("qid"), "error": "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())})
            continue
        if m.task_code not in tasks:
            errors.append({"row": i, "qid": m.qid, "error": f"unknown ECO task {m.task_code}"})
            continue
        if not set(m.correct) <= set(m.options):
            errors.append({"row": i, "qid": m.qid, "error": "correct answer not among options"})
            continue
        if m.qid in existing_ids:
            dups.append({"row": i, "qid": m.qid, "reason": "question ID already exists"})
            continue
        ns = _norm(m.stem)
        match = next((qid for qid, st in existing + seen_stems if SequenceMatcher(None, st, ns).ratio() >= similarity), None)
        if match:
            dups.append({"row": i, "qid": m.qid, "reason": f"similar wording to {match}"})
            continue
        seen_stems.append((m.qid, ns))
        valid.append(m.model_dump())
    return {"valid": valid, "errors": errors, "duplicates": dups}


def commit_import(actor, valid_rows: list[dict], source_name: str, licence_confirmed: bool) -> int:
    require(actor.as_dict(), "imports.run")
    if not licence_confirmed:
        raise PermissionError("Confirm you are authorised to import this material.")
    with session_scope() as s:
        for r in valid_rows:
            s.add(question_from_dict(r, source_type="imported", attribution=source_name, status="draft"))
        audit(s, actor.id, "questions.import", source_name, count=len(valid_rows))
        track(s, actor.id, "import", "source_library", count=len(valid_rows), source=source_name)
    return len(valid_rows)


def find_internal_duplicates(similarity: float = 0.88) -> list[dict]:
    with session_scope() as s:
        qs = [(q.qid, _norm(q.stem)) for q in s.scalars(select(Question))]
    out = []
    for i in range(len(qs)):
        for j in range(i + 1, len(qs)):
            r = SequenceMatcher(None, qs[i][1], qs[j][1]).ratio()
            if r >= similarity:
                out.append({"a": qs[i][0], "b": qs[j][0], "similarity": round(r, 2)})
    return out
