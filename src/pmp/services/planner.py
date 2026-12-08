"""Personalised study planner with 8 phases, missed-session recovery and final revision plans."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from ..db import session_scope
from ..models import StudyPlan, StudyPlanItem, User
from .audit import track
from .content import lessons

PHASES = {
    1: "Diagnostic assessment",
    2: "ECO syllabus learning",
    3: "Book-based detailed learning",
    4: "Topic-wise question practice",
    5: "Mixed scenario practice",
    6: "Full-length mock exams",
    7: "Weak-area improvement",
    8: "Final revision",
}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
# Share of study days per phase (phases 1 and 8 get fixed minimums)
PHASE_SHARE = {2: 0.32, 3: 0.14, 4: 0.16, 5: 0.10, 6: 0.10, 7: 0.10}


def study_days_between(start: date, end: date, days: list[str]) -> list[date]:
    out, d = [], start
    while d < end:
        if DAY_NAMES[d.weekday()] in days:
            out.append(d)
        d += timedelta(days=1)
    return out


def build_items(start: date, exam: date, days: list[str], session_minutes: int, hours_per_week: float) -> list[dict]:
    """Return plan items. Daily minutes are capped by the weekly hours budget (realistic workload)."""
    slots = study_days_between(start, exam, days)
    if not slots:
        return []
    per_day = min(session_minutes, int(hours_per_week * 60 / max(len(days), 1)) or session_minutes)
    items: list[dict] = []
    n = len(slots)
    final = min(7, max(1, n // 6))
    diag = 1
    middle = slots[diag:n - final]
    alloc, cursor = {}, 0
    for ph, share in PHASE_SHARE.items():
        k = max(1, round(len(middle) * share)) if middle else 0
        alloc[ph] = middle[cursor:cursor + k]
        cursor += k
    if cursor < len(middle):
        alloc[7] = alloc.get(7, []) + middle[cursor:]

    items.append({"day": slots[0], "phase": 1, "title": "Diagnostic: 20-question quick check + set your baseline",
                  "ref": "mock:quick", "minutes": per_day})
    les = lessons()
    for i, d in enumerate(alloc.get(2, [])):
        chunk = les[i * len(les) // max(len(alloc[2]), 1):(i + 1) * len(les) // max(len(alloc[2]), 1)] or [les[i % len(les)]]
        for l in chunk:
            items.append({"day": d, "phase": 2, "title": f"Study {l['task_code']} {l['title']}", "ref": f"lesson:{l['slug']}",
                          "minutes": max(20, per_day // len(chunk))})
    for d in alloc.get(3, []):
        items.append({"day": d, "phase": 3, "title": "Book Workspace: read and annotate one PMBOK section",
                      "ref": "book", "minutes": per_day})
    for i, d in enumerate(alloc.get(4, [])):
        dom = ["D1", "D2", "D3"][i % 3]
        items.append({"day": d, "phase": 4, "title": f"Topic practice: 20 questions, domain {dom}", "ref": f"practice:{dom}",
                      "minutes": per_day})
    for d in alloc.get(5, []):
        items.append({"day": d, "phase": 5, "title": "Mixed scenario practice: 30 questions + review", "ref": "practice:mixed",
                      "minutes": per_day})
    for i, d in enumerate(alloc.get(6, [])):
        if i % 2 == 0:
            items.append({"day": d, "phase": 6, "title": "Mock exam (full or short) under timed conditions",
                          "ref": "mock:full", "minutes": max(per_day, 120)})
        else:
            items.append({"day": d, "phase": 6, "title": "Review last mock: every wrong answer + mistake notebook",
                          "ref": "mistakes", "minutes": per_day})
    for d in alloc.get(7, []):
        items.append({"day": d, "phase": 7, "title": "Weak-area drill: adaptive practice + re-read weak lessons",
                      "ref": "practice:adaptive", "minutes": per_day})
    for d in slots[n - final:]:
        items.append({"day": d, "phase": 8, "title": "Final revision: flashcards, formulas, quick notes",
                      "ref": "flashcards", "minutes": per_day})
    return items


def create_plan(user_id: int) -> int:
    with session_scope() as s:
        u = s.get(User, user_id)
        if not u.target_exam_date:
            raise ValueError("Set a target exam date first.")
        for p in s.scalars(select(StudyPlan).where(StudyPlan.user_id == user_id, StudyPlan.active.is_(True))):
            p.active = False
        params = {"exam": u.target_exam_date.isoformat(), "days": u.study_days, "session_minutes": u.session_minutes,
                  "hours_per_week": u.hours_per_week, "level": u.knowledge_level}
        plan = StudyPlan(user_id=user_id, params=params)
        s.add(plan)
        s.flush()
        for it in build_items(date.today(), u.target_exam_date, u.study_days, u.session_minutes, u.hours_per_week):
            s.add(StudyPlanItem(plan_id=plan.id, **it))
        track(s, user_id, "plan_created", "planner")
        return plan.id


def active_plan(user_id: int) -> dict | None:
    with session_scope() as s:
        p = s.scalar(select(StudyPlan).where(StudyPlan.user_id == user_id, StudyPlan.active.is_(True)))
        if not p:
            return None
        items = s.scalars(select(StudyPlanItem).where(StudyPlanItem.plan_id == p.id).order_by(StudyPlanItem.day)).all()
        return {"id": p.id, "params": p.params, "items": [
            {"id": i.id, "day": i.day, "phase": i.phase, "phase_name": PHASES[i.phase], "title": i.title, "ref": i.ref,
             "minutes": i.minutes, "done": i.done, "actual_minutes": i.actual_minutes} for i in items]}


def mark_item(user_id: int, item_id: int, done: bool, actual_minutes: int) -> None:
    with session_scope() as s:
        it = s.get(StudyPlanItem, item_id)
        plan = s.get(StudyPlan, it.plan_id) if it else None
        if not plan or plan.user_id != user_id:
            raise PermissionError("Not your plan")
        it.done = done
        it.actual_minutes = actual_minutes
        track(s, user_id, "plan_item_done" if done else "plan_item_undone", "planner", minutes=actual_minutes)


MIN_CHUNK = 15  # minutes; smaller catch-up blocks are not useful study sessions


def redistribute_missed(user_id: int, max_daily_factor: float = 1.25) -> int:
    """Re-schedule unfinished past items onto upcoming study days (before final revision)
    without any day exceeding `max_daily_factor` x the session length. Missed work that does
    not fit whole is split into catch-up blocks of at least MIN_CHUNK minutes spread over
    several days. Items that cannot be placed at all stay where they are and are reported.
    Returns the number of missed items re-scheduled."""
    today = date.today()
    with session_scope() as s:
        p = s.scalar(select(StudyPlan).where(StudyPlan.user_id == user_id, StudyPlan.active.is_(True)))
        if not p:
            return 0
        items = s.scalars(select(StudyPlanItem).where(StudyPlanItem.plan_id == p.id)).all()
        missed = sorted([i for i in items if i.day < today and not i.done], key=lambda i: (i.day, i.phase))
        future_days = sorted({i.day for i in items if i.day >= today and i.phase < 8})
        if not missed or not future_days:
            return 0
        cap = int(p.params.get("session_minutes", 60) * max_daily_factor)
        load = {d: sum(i.minutes for i in items if i.day == d) for d in future_days}
        moved = 0
        for m in missed:
            # Plan the placement first; only commit if the whole item fits somewhere.
            remaining, plan = m.minutes, []
            for d in future_days:
                slack = cap - load[d]
                if slack >= remaining:
                    plan.append((d, remaining))
                    remaining = 0
                    break
                if slack >= MIN_CHUNK:
                    plan.append((d, slack))
                    remaining -= slack
            if remaining > 0:
                continue  # not enough spare capacity before final revision; left as missed
            parts = len(plan)
            for k, (d, mins) in enumerate(plan, 1):
                load[d] += mins
                if k == 1:
                    target = m
                else:
                    target = StudyPlanItem(plan_id=p.id, phase=m.phase, ref=m.ref, title=m.title)
                    s.add(target)
                target.day, target.minutes = d, mins
                if parts > 1:
                    base = m.title.split(" (catch-up")[0]
                    target.title = f"{base} (catch-up {k}/{parts})"
            moved += 1
        track(s, user_id, "plan_redistributed", "planner", moved=moved, unplaced=len(missed) - moved)
        return moved


def planned_vs_actual(user_id: int) -> dict:
    plan = active_plan(user_id)
    if not plan:
        return {}
    today = date.today()
    past = [i for i in plan["items"] if i["day"] <= today]
    return {"planned_minutes": sum(i["minutes"] for i in past), "actual_minutes": sum(i["actual_minutes"] for i in past),
            "done": sum(1 for i in past if i["done"]), "due": len(past),
            "missed": sum(1 for i in past if not i["done"] and i["day"] < today)}


FINAL_7_DAYS = [
    ("Day 7", "Full-length mock under exam conditions (timed, with two 10-minute breaks)."),
    ("Day 6", "Review every wrong answer from the mock; update the mistake notebook."),
    ("Day 5", "Weakest domain: re-read lessons and do 40 targeted questions."),
    ("Day 4", "Second weakest domain + agile/hybrid mindset review."),
    ("Day 3", "Formula Lab drill (EVM, PERT, channels, EMV) and flashcards due."),
    ("Day 2", "Short mixed exam (60 questions). Light review of exam traps only."),
    ("Day 1", "Rest. Skim quick-revision notes for 30 minutes max. Confirm logistics."),
]
FINAL_24H = [
    "Confirm exam time, time zone and test-centre address (or online check-in time).",
    "Prepare valid ID matching your PMI registration name exactly.",
    "Online exam: run the Pearson VUE system test, clear your desk, check webcam and internet.",
    "Plan to arrive (or check in) early.",
    "Review only quick-revision notes and formulas; no new topics.",
    "Sleep well; eat and hydrate before the exam.",
    "During the exam: read the last sentence of each question first, think 'servant leader / PMI mindset', mark and move on when stuck, use both breaks.",
]
