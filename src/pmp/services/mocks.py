"""Mock exam simulator."""
from __future__ import annotations

import random
from collections import defaultdict

from sqlalchemy import select

from ..db import session_scope
from ..models import MockAttempt, MockExam, Question, QuestionAttempt, utcnow
from .audit import track
from .content import current_syllabus, lessons, task_index
from .questions import practice_pool_statuses, q_to_dict


def exams() -> list[dict]:
    with session_scope() as s:
        return [{c.name: getattr(m, c.name) for c in MockExam.__table__.columns} for m in s.scalars(select(MockExam))]


def build_question_set(exam: dict, include_drafts: bool) -> tuple[list[int], str]:
    """Pick questions following ECO domain weights. Returns (ids, warning)."""
    statuses = practice_pool_statuses(include_drafts)
    with session_scope() as s:
        pool = s.execute(select(Question.id, Question.domain_code).where(Question.review_status.in_(statuses))).all()
    by_dom = defaultdict(list)
    for qid, dom in pool:
        by_dom[dom].append(qid)
    n = exam["num_questions"]
    if exam.get("domain_code"):
        ids = by_dom.get(exam["domain_code"], [])
        random.shuffle(ids)
        chosen = ids[:n]
    else:
        weights = {d["code"]: d["weight"] / 100 for d in current_syllabus()["domains"]}
        chosen = []
        for dom, w in weights.items():
            ids = by_dom.get(dom, [])
            random.shuffle(ids)
            chosen += ids[: round(n * w)]
        random.shuffle(chosen)
        chosen = chosen[:n]
    warn = ""
    if len(chosen) < n:
        warn = (f"Only {len(chosen)} eligible questions are available for this exam (needs {n}). "
                "The exam will run with the available questions; time is scaled proportionally.")
    return chosen, warn


def start(user_id: int, exam_id: int, include_drafts: bool) -> tuple[int, str]:
    with session_scope() as s:
        m = s.get(MockExam, exam_id)
        exam = {c.name: getattr(m, c.name) for c in MockExam.__table__.columns}
    ids, warn = build_question_set(exam, include_drafts)
    if not ids:
        raise ValueError("No eligible questions available. Ask an admin to approve questions, or enable draft questions.")
    with session_scope() as s:
        a = MockAttempt(user_id=user_id, mock_exam_id=exam_id, question_ids=ids)
        s.add(a)
        s.flush()
        track(s, user_id, "mock_start", "mock_exams", exam=exam["name"], questions=len(ids))
        return a.id, warn


def get_attempt(user_id: int, attempt_id: int) -> dict:
    with session_scope() as s:
        a = s.get(MockAttempt, attempt_id)
        if not a or a.user_id != user_id:
            raise PermissionError("Not your exam attempt")
        m = s.get(MockExam, a.mock_exam_id)
        qs = {q.id: q_to_dict(q) for q in s.scalars(select(Question).where(Question.id.in_(a.question_ids)))}
        minutes = m.minutes * len(a.question_ids) / max(m.num_questions, 1) if m.timed else 0
        return {"id": a.id, "exam": m.name, "timed": m.timed, "minutes": round(minutes, 1),
                "full_format": m.kind == "full", "questions": [qs[i] for i in a.question_ids if i in qs],
                "answers": dict(a.answers), "marked": list(a.marked), "times": dict(a.times),
                "started_at": a.started_at, "submitted_at": a.submitted_at, "score_pct": a.score_pct, "report": a.report}


def save_progress(user_id: int, attempt_id: int, answers: dict, marked: list, times: dict) -> None:
    with session_scope() as s:
        a = s.get(MockAttempt, attempt_id)
        if not a or a.user_id != user_id or a.submitted_at:
            return
        a.answers = {str(k): v for k, v in answers.items()}
        a.marked = list(marked)
        a.times = {str(k): v for k, v in times.items()}


def submit(user_id: int, attempt_id: int, answers: dict, marked: list, times: dict) -> dict:
    save_progress(user_id, attempt_id, answers, marked, times)
    att = get_attempt(user_id, attempt_id)
    tidx = task_index()
    les_by_task = {l["task_code"]: l for l in lessons()}
    dom_stats, task_stats = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    wrong, total_time = [], 0.0
    with session_scope() as s:
        for q in att["questions"]:
            sel = att["answers"].get(str(q["id"]), [])
            ok = bool(sel) and sorted(sel) == sorted(q["correct"])
            secs = float(att["times"].get(str(q["id"]), 0))
            total_time += secs
            dom_stats[q["domain_code"]][1] += 1
            task_stats[q["task_code"]][1] += 1
            if ok:
                dom_stats[q["domain_code"]][0] += 1
                task_stats[q["task_code"]][0] += 1
            else:
                wrong.append({"qid": q["qid"], "task": q["task_code"], "selected": sel, "correct": q["correct"],
                              "unanswered": not sel})
            if sel:
                s.add(QuestionAttempt(user_id=user_id, question_id=q["id"], selected=sel, is_correct=ok,
                                      seconds=secs, mode="mock", mock_attempt_id=attempt_id))
        n = len(att["questions"])
        correct = n - len(wrong)
        score = round(100 * correct / n, 1) if n else 0
        weakest = sorted(task_stats.items(), key=lambda kv: kv[1][0] / kv[1][1])
        recs = []
        for tc, (c, t) in weakest[:5]:
            if c < t:
                les = les_by_task.get(tc)
                recs.append({"task": tc, "title": tidx.get(tc, {}).get("title", tc), "accuracy": round(100 * c / t),
                             "lesson": les["slug"] if les else None})
        report = {
            "correct": correct, "total": n, "score_pct": score,
            "unanswered": sum(1 for w in wrong if w["unanswered"]),
            "domains": {d: {"correct": c, "total": t, "pct": round(100 * c / t, 1)} for d, (c, t) in dom_stats.items()},
            "tasks": {k: {"correct": c, "total": t, "pct": round(100 * c / t, 1)} for k, (c, t) in task_stats.items()},
            # Average over answered questions only: unanswered ones would drag it towards zero
            "avg_seconds": round(total_time / answered, 1) if (answered := n - sum(1 for w in wrong if w["unanswered"])) else 0,
            "answered": answered, "total_minutes": round(total_time / 60, 1),
            "wrong": wrong, "recommendations": recs,
            "note": "Internal practice estimate only. Not an official PMI score or a pass prediction.",
        }
        a = s.get(MockAttempt, attempt_id)
        a.submitted_at = utcnow()
        a.score_pct = score
        a.report = report
        track(s, user_id, "mock_complete", "mock_exams", score=score, questions=n, exam=att["exam"])
    return report


def history(user_id: int) -> list[dict]:
    with session_scope() as s:
        rows = s.execute(select(MockAttempt, MockExam.name).join(MockExam, MockExam.id == MockAttempt.mock_exam_id)
                         .where(MockAttempt.user_id == user_id).order_by(MockAttempt.started_at.desc())).all()
        return [{"id": a.id, "exam": name, "started": a.started_at, "submitted": a.submitted_at,
                 "score": a.score_pct, "questions": len(a.question_ids)} for a, name in rows]
