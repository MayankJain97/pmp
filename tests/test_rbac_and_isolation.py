import pytest


def test_role_permission_matrix():
    from pmp.rbac import has_perm

    assert has_perm("super_admin", "updates.approve")
    assert not has_perm("admin", "updates.approve")
    assert has_perm("admin", "analytics.export")
    assert has_perm("instructor", "questions.review") and not has_perm("instructor", "questions.approve")
    assert has_perm("student", "mock.take") and not has_perm("student", "analytics.view")
    assert has_perm("auditor", "analytics.view") and not has_perm("auditor", "questions.practice")
    assert not has_perm("auditor", "content.edit")


def test_student_cannot_create_users_or_view_analytics(users):
    from datetime import date

    from pmp.rbac import PermissionDenied
    from pmp.services import analytics, auth

    with pytest.raises(PermissionDenied):
        auth.create_user(users["s1"], "hacker", "Str0ngPassw0rd!", "student")
    with pytest.raises(PermissionDenied):
        analytics.admin_overview(users["s1"], date.today(), date.today())
    with pytest.raises(PermissionDenied):
        auth.list_users(users["s1"])


def test_admin_cannot_create_super_admin_or_admin(users):
    from pmp.rbac import PermissionDenied
    from pmp.services import auth

    with pytest.raises(PermissionDenied):
        auth.create_user(users["admin"], "boss2", "Str0ngPassw0rd!", "super_admin")
    with pytest.raises(PermissionDenied):
        auth.create_user(users["admin"], "adm2", "Str0ngPassw0rd!", "admin")
    u = auth.create_user(users["admin"], "newstudent", "Str0ngPassw0rd!", "student")
    assert u.must_change_password


def test_admin_cannot_disable_super_admin(users):
    from pmp.rbac import PermissionDenied
    from pmp.services import auth

    with pytest.raises(PermissionDenied):
        auth.set_active(users["admin"], users["super"].id, False)


def test_auditor_sees_aggregates_only(users):
    from datetime import date

    from pmp.services import analytics

    ov = analytics.admin_overview(users["aud"], date.today(), date.today())
    assert ov["user_level_allowed"] is False and ov["per_user"].empty


def test_student_data_isolation(users):
    from pmp.services import flashcards, mocks, planner, questions

    q = questions.filter_questions(users["s1"].id, limit=1)[0]
    questions.record_attempt(users["s1"].id, q["id"], ["Z"], 10)
    ms = questions.mistakes(users["s1"].id)
    assert ms and not questions.mistakes(users["s2"].id)
    with pytest.raises(PermissionError):
        questions.categorise_mistake(users["s2"].id, ms[0]["attempt_id"], "Knowledge gap", "")
    aid, _ = mocks.start(users["s1"].id, mocks.exams()[2]["id"], include_drafts=True)
    with pytest.raises(PermissionError):
        mocks.get_attempt(users["s2"].id, aid)
    # personal flashcards are invisible to others
    flashcards.add_card(users["s1"].id, "secret front", "secret back")
    assert not any(c["front"] == "secret front" for c in flashcards.due_cards(users["s2"].id, "My cards", limit=100))


def test_plan_item_ownership(users):
    from datetime import date, timedelta

    from pmp.db import session_scope
    from pmp.models import User
    from pmp.services import planner

    with session_scope() as s:
        s.get(User, users["s1"].id).target_exam_date = date.today() + timedelta(days=60)
    planner.create_plan(users["s1"].id)
    item = planner.active_plan(users["s1"].id)["items"][0]
    with pytest.raises(PermissionError):
        planner.mark_item(users["s2"].id, item["id"], True, 30)


def test_opted_out_user_hidden_from_admin_but_not_super(users):
    from datetime import date

    from pmp.db import session_scope
    from pmp.models import User
    from pmp.services import analytics

    with session_scope() as s:
        s.get(User, users["s2"].id).analytics_consent = False
    a = analytics.admin_overview(users["admin"], date.today(), date.today())["per_user"]
    sup = analytics.admin_overview(users["super"], date.today(), date.today())["per_user"]
    assert "stud2" not in set(a["username"]) and "stud2" in set(sup["username"])
