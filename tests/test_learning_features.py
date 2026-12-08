import json
from datetime import date, timedelta

import pytest


def test_syllabus_loaded_completely(db):
    from pmp.services.content import current_syllabus

    syl = current_syllabus()
    assert syl["code"] == "ECO-2026-07"
    assert [d["weight"] for d in syl["domains"]] == [33, 41, 26]
    assert [len(d["tasks"]) for d in syl["domains"]] == [8, 10, 8]
    assert all(t["enablers"] for d in syl["domains"] for t in d["tasks"])
    assert syl["exam_format"]["total_questions"] == 180 and syl["exam_format"]["minutes"] == 240


def test_every_task_has_a_complete_lesson(db):
    from pmp.services.content import lessons, task_index

    required = ["definition", "explanation", "why", "when", "how", "steps", "example", "scenario", "predictive", "agile",
                "hybrid", "documents", "roles", "terms", "mistakes", "mindset", "traps", "takeaways", "revision"]
    ls = {l["task_code"]: l for l in lessons()}
    assert set(ls) == set(task_index())
    for tc, l in ls.items():
        missing = [k for k in required if not l["body"].get(k)]
        assert not missing, f"{tc} missing {missing}"


def test_coverage_is_not_reported_complete_while_questions_are_draft(db):
    from pmp.services import syllabus

    cov = syllabus.coverage()
    assert len(cov) == 26
    assert all(r["lesson"] and r["questions_any"] and r["flashcards"] for r in cov)
    assert not any(r["complete"] for r in cov)  # nothing approved yet -> honestly incomplete


def test_syllabus_version_comparison(db):
    from pmp.services import syllabus

    cmp = syllabus.compare("ECO-2021-01", "ECO-2026-07")
    statuses = {t["status"] for t in cmp["tasks"]}
    assert {"added", "removed"} <= statuses
    assert {w["domain"]: (w["old"], w["new"]) for w in cmp["weights"]}["Business Environment"] == (8, 26)


def test_question_bank_quality_batch_001(db):
    from pmp.services import questions
    from pmp.services.content import task_index

    qs = questions.filter_questions(0)
    assert len(qs) == 50
    tasks = set(task_index())
    for q in qs:
        keys = {o["key"] for o in q["options"]}
        assert set(q["correct"]) <= keys and len(keys) >= 4
        assert q["task_code"] in tasks and q["explanation"] and q["source_attribution"]
        assert set(q["option_explanations"]) == keys - set(q["correct"]), q["qid"]
        assert q["review_status"] == "draft"
    assert {q["task_code"] for q in qs} == tasks  # every task has at least one question


def test_status_counts_never_present_target_as_achieved(db):
    from pmp.services import questions

    c = questions.status_counts()
    assert c["generated"] == 50 and c["draft"] == 50 and c["approved"] == 0 and c["target"] == 2000


def test_filters_attempts_bookmarks_and_weak_tasks(users):
    from pmp.services import questions as Q

    uid = users["s1"].id
    agile = Q.filter_questions(uid, approach=["agile"])
    assert agile and all(q["approach"] == "agile" for q in agile)
    d1 = Q.filter_questions(uid, domains=["D1"], difficulty=["medium"])
    assert all(q["domain_code"] == "D1" and q["difficulty"] == "medium" for q in d1)
    q = d1[0]
    wrong = next(o["key"] for o in q["options"] if o["key"] not in q["correct"])
    assert Q.record_attempt(uid, q["id"], [wrong], 30, "high") is False
    assert Q.record_attempt(uid, q["id"], q["correct"], 20) is True
    assert len(Q.filter_questions(uid, seen="attempted")) == 1
    assert len(Q.filter_questions(uid, seen="unseen")) == 49
    assert Q.filter_questions(uid, seen="incorrect") == []  # last attempt was correct
    assert Q.toggle_bookmark(uid, q["id"]) is True
    assert [b["id"] for b in Q.filter_questions(uid, seen="bookmarked")] == [q["id"]]
    assert Q.weak_tasks(uid, min_attempts=1)[0]["accuracy"] == 50.0
    assert len(Q.adaptive_set(uid, 10, True)) == 10


def test_draft_questions_excluded_when_not_allowed(users):
    from pmp.services import questions as Q

    assert Q.filter_questions(users["s1"].id, statuses=Q.practice_pool_statuses(False)) == []


def test_review_workflow_permissions(users):
    from pmp.rbac import PermissionDenied
    from pmp.services import questions as Q

    q = Q.filter_questions(0, limit=1)[0]
    Q.set_review_status(users["editor"], q["id"], "reviewed")
    with pytest.raises(PermissionDenied):
        Q.set_review_status(users["editor"], q["id"], "approved")
    Q.set_review_status(users["admin"], q["id"], "approved")
    assert Q.status_counts()["approved"] == 1


def test_mock_exam_full_flow(users):
    from pmp.services import mocks

    uid = users["s1"].id
    full = next(e for e in mocks.exams() if e["kind"] == "full")
    aid, warn = mocks.start(uid, full["id"], include_drafts=True)
    assert "Only 50 eligible questions" in warn  # honest about the small pool
    att = mocks.get_attempt(uid, aid)
    assert len(att["questions"]) <= 50 and att["minutes"] < 240
    answers = {str(q["id"]): q["correct"] for q in att["questions"][:10]}
    rep = mocks.submit(uid, aid, answers, [], {k: 60 for k in answers})
    assert rep["correct"] == 10 and rep["unanswered"] == rep["total"] - 10
    assert set(rep["domains"]) <= {"D1", "D2", "D3"} and rep["recommendations"]
    assert "not an official pmi score" in rep["note"].lower()
    assert mocks.history(uid)[0]["score"] == rep["score_pct"]


def test_domain_mock_only_uses_that_domain(users):
    from pmp.services import mocks

    ex = next(e for e in mocks.exams() if e["domain_code"] == "D3")
    aid, _ = mocks.start(users["s1"].id, ex["id"], True)
    assert {q["domain_code"] for q in mocks.get_attempt(users["s1"].id, aid)["questions"]} == {"D3"}


def test_sm2_algorithm():
    from pmp.services.flashcards import sm2

    ef, iv, reps = sm2(5, 2.5, 0, 0)
    assert (iv, reps) == (1, 1) and ef == 2.6
    ef, iv, reps = sm2(4, ef, iv, reps)
    assert (iv, reps) == (6, 2)
    ef, iv2, reps = sm2(4, ef, iv, reps)
    assert iv2 == round(6 * ef) and reps == 3
    ef, iv, reps = sm2(1, ef, iv2, reps)
    assert (iv, reps) == (1, 0)
    assert sm2(0, 1.3, 1, 0)[0] == 1.3  # floor


def test_flashcard_review_and_stats(users):
    from pmp.services import flashcards as F

    uid = users["s1"].id
    before = F.stats(uid)
    card = F.due_cards(uid, limit=1)[0]
    F.review(uid, card["id"], 5)
    after = F.stats(uid)
    assert after["new"] == before["new"] - 1 and after["due_today"] == before["due_today"] - 1


def test_planner_builds_all_phases_and_respects_workload(users):
    from pmp.db import session_scope
    from pmp.models import User
    from pmp.services import planner

    uid = users["s1"].id
    with session_scope() as s:
        u = s.get(User, uid)
        u.target_exam_date = date.today() + timedelta(days=90)
        u.study_days, u.session_minutes, u.hours_per_week = ["Mon", "Wed", "Fri", "Sat"], 60, 6
    planner.create_plan(uid)
    p = planner.active_plan(uid)
    assert {i["phase"] for i in p["items"]} == set(range(1, 9))
    assert all(i["day"] < date.today() + timedelta(days=90) for i in p["items"])
    assert all(planner.DAY_NAMES[i["day"].weekday()] in ["Mon", "Wed", "Fri", "Sat"] for i in p["items"])


def test_missed_session_recovery_does_not_overload(users):
    from pmp.db import session_scope
    from pmp.models import StudyPlanItem, User
    from pmp.services import planner

    uid = users["s1"].id
    with session_scope() as s:
        s.get(User, uid).target_exam_date = date.today() + timedelta(days=60)
    planner.create_plan(uid)
    p = planner.active_plan(uid)
    with session_scope() as s:  # pretend the first 3 items were scheduled in the past and missed
        for it in p["items"][:3]:
            s.get(StudyPlanItem, it["id"]).day = date.today() - timedelta(days=2)
    moved = planner.redistribute_missed(uid)
    p2 = planner.active_plan(uid)
    assert moved >= 1
    cap = int(60 * 1.25)
    per_day = {}
    for i in p2["items"]:
        if i["day"] >= date.today() and i["phase"] < 8:
            per_day[i["day"]] = per_day.get(i["day"], 0) + i["minutes"]
    missed_ids = {x["id"] for x in p["items"][:3]}
    moved_days = {i["day"] for i in p2["items"] if i["id"] in missed_ids and i["day"] >= date.today()}
    assert moved_days
    catchup_days = {i["day"] for i in p2["items"] if "(catch-up" in i["title"]}
    assert all(per_day[d] <= cap for d in moved_days | catchup_days)
    # No study time is lost: total planned minutes are unchanged by the redistribution
    assert sum(i["minutes"] for i in p2["items"]) == sum(i["minutes"] for i in p["items"])


def test_activity_tracking_and_admin_analytics(users):
    from pmp.services import analytics, auth
    from pmp.services import questions as Q

    auth.login("stud1", users["pw"])
    analytics.log_page_view(users["s1"].id, "dashboard")
    analytics.mark_lesson(users["s1"].id, "d1-t1-common-vision", "opened")
    analytics.mark_lesson(users["s1"].id, "d1-t1-common-vision", "completed")
    q = Q.filter_questions(users["s1"].id, limit=1)[0]
    Q.record_attempt(users["s1"].id, q["id"], q["correct"], 40)
    ov = analytics.admin_overview(users["super"], date.today() - timedelta(days=1), date.today())
    row = ov["per_user"].set_index("username").loc["stud1"]
    assert row["questions"] == 1 and row["accuracy"] == 100.0 and row["lessons_completed"] == 1
    assert row["logins_total"] == 1 and ov["dau"] >= 1 and "dashboard" in ov["modules"]
    assert "not verified" in ov["label"]
    csv_bytes = analytics.export_csv(users["admin"], ov["per_user"])
    assert b"stud1" in csv_bytes
    assert analytics.user_summary(users["s1"].id)["lessons_completed"] == 1


def test_approx_active_time_ignores_idle_gaps():
    from datetime import datetime

    from pmp.services.analytics import approx_active_minutes

    t0 = datetime(2026, 1, 1, 10, 0)
    ts = [t0, t0 + timedelta(minutes=2), t0 + timedelta(minutes=4), t0 + timedelta(minutes=60)]
    assert approx_active_minutes(ts) == 4.0


def test_import_validation_and_duplicates(users):
    from pmp.services import questions as Q

    rows = [
        {"qid": "IMP-1", "stem": "A brand new imported question about stakeholder registers?", "options": {"A": "x", "B": "y"},
         "correct": ["A"], "explanation": "Because x is right.", "task_code": "D1.T4"},
        {"qid": "IMP-2", "stem": "Bad task code question here for testing purposes?", "options": {"A": "x", "B": "y"},
         "correct": ["A"], "explanation": "Because x is right.", "task_code": "D9.T9"},
        {"qid": "IMP-3", "stem": "In an agile project, who is primarily responsible for owning and communicating the product vision?",
         "options": {"A": "x", "B": "y"}, "correct": ["A"], "explanation": "Because x is right.", "task_code": "D1.T1"},
        {"qid": "Q-B001-001", "stem": "Duplicate id but different wording entirely for this test?", "options": {"A": "x", "B": "y"},
         "correct": ["A"], "explanation": "Because x is right.", "task_code": "D1.T1"},
        {"qid": "IMP-5", "stem": "Correct answer not in the options list at all?", "options": {"A": "x", "B": "y"},
         "correct": ["C"], "explanation": "Because x is right.", "task_code": "D1.T1"},
    ]
    res = Q.validate_import(rows)
    assert [r["qid"] for r in res["valid"]] == ["IMP-1"]
    assert {e["qid"] for e in res["errors"]} == {"IMP-2", "IMP-5"}
    assert {d["qid"] for d in res["duplicates"]} == {"IMP-3", "Q-B001-001"}
    with pytest.raises(PermissionError):
        Q.commit_import(users["admin"], res["valid"], "Test source", licence_confirmed=False)
    assert Q.commit_import(users["admin"], res["valid"], "Test source", licence_confirmed=True) == 1
    imp = Q.filter_questions(0, source_type="imported")
    assert imp[0]["source_attribution"] == "Test source" and imp[0]["review_status"] == "draft"


def test_csv_and_jsonl_parsing():
    from pmp.services import questions as Q

    csv_raw = b"qid,stem,option_a,option_b,correct,explanation,task_code\nC1,Some stem text here?,yes,no,A|B,expl text,D1.T1\n"
    rows = Q.parse_upload("q.csv", csv_raw)
    assert rows[0]["options"] == {"A": "yes", "B": "no"} and rows[0]["correct"] == ["A", "B"]
    jl = Q.parse_upload("q.jsonl", b'{"qid":"J1"}\n{"qid":"J2"}\n')
    assert [r["qid"] for r in jl] == ["J1", "J2"]


def test_no_internal_duplicates_in_shipped_bank(db):
    from pmp.services import questions as Q

    assert Q.find_internal_duplicates() == []


def test_source_attribution_and_library(db):
    from sqlalchemy import select

    from pmp.db import session_scope
    from pmp.models import Question, Source

    with session_scope() as s:
        assert all(q.source_attribution for q in s.scalars(select(Question)))
        srcs = s.scalars(select(Source)).all()
        assert any(x.category == "Official PMI sources" and "pmi.org" in x.url for x in srcs)
        assert all(x.licence and x.date_checked for x in srcs)


def test_content_update_requires_approval_and_supports_rollback(users):
    from pmp.rbac import PermissionDenied
    from pmp.services import updates
    from pmp.services.content import lessons

    les = next(l for l in lessons() if l["slug"] == "d3-t5-risk")
    body = dict(les["body"], definition="UPDATED DEFINITION")
    cv = updates.propose(users["admin"], "lesson", "d3-t5-risk", {"title": les["title"], "body": body}, "test", "unit test")
    assert next(l for l in lessons() if l["slug"] == "d3-t5-risk")["body"]["definition"] != "UPDATED DEFINITION"
    with pytest.raises(PermissionDenied):
        updates.decide(users["admin"], cv, True)  # admin cannot approve
    updates.decide(users["super"], cv, True)
    assert next(l for l in lessons() if l["slug"] == "d3-t5-risk")["body"]["definition"] == "UPDATED DEFINITION"
    assert updates.pending()[0]["affected"]["questions"]  # impact analysis lists affected questions
    updates.rollback(users["super"], cv)
    assert next(l for l in lessons() if l["slug"] == "d3-t5-risk")["body"]["definition"] == les["body"]["definition"]


def test_personal_data_export_and_retention(users):
    from pmp.services import analytics

    analytics.log_page_view(users["s1"].id, "dashboard")
    data = analytics.export_my_data(users["s1"].id)
    assert data["profile"]["username"] == "stud1" and data["activity"]
    assert json.dumps(data, default=str)
    assert analytics.purge_activity(users["super"], 30) == 0
