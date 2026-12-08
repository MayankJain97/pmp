from datetime import date

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from pmp.services import analytics, flashcards, planner, questions
from pmp.services.content import current_syllabus, lessons
from pmp.ui.session import guard, local, now_local
from pmp.ui.theme import BLUE, DOMAIN_COLORS, GOLD, TEAL, VIOLET, bar, card, esc, kpi_row, note, pill, plotly_layout
from pmp.db import session_scope
from pmp.models import User

user = guard("progress.own", "dashboard")

with session_scope() as s:
    u = s.get(User, user.id)
    exam_date, hours_week, onboarded = u.target_exam_date, u.hours_per_week, u.onboarded

summary = analytics.user_summary(user.id)
lp = analytics.lesson_progress(user.id)
all_lessons = lessons()
fc = flashcards.stats(user.id)
pva = planner.planned_vs_actual(user.id)
syl = current_syllabus()

hour = now_local().hour
greet = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
days_left = (exam_date - date.today()).days if exam_date else None
st.markdown(
    f'<div class="pm-hero"><h1>{greet}, {esc(user.full_name.split()[0] if user.full_name else user.username)}</h1>'
    f'<p class="sub">{"Exam on " + exam_date.strftime("%d %b %Y") + f" · {days_left} days to go" if exam_date else "Set your target exam date in the Study Planner to unlock your personalised roadmap."}'
    f' · Syllabus: {esc(syl.get("code", ""))}</p></div>', unsafe_allow_html=True)

if not onboarded:
    note("Welcome! Start in the Study Planner: answer a few onboarding questions and your personal 8-phase roadmap is generated.")
    if st.button("Open Study Planner", type="primary"):
        st.switch_page("views/02_study_planner.py")

lessons_pct = round(100 * summary["lessons_completed"] / len(all_lessons)) if all_lessons else 0
acc = summary["accuracy"]
mock_last = summary["mock_scores"][-1]["score"] if summary["mock_scores"] else None
# Overall preparation = simple blend, clearly labelled as an internal estimate
prep = round(0.45 * lessons_pct + 0.35 * (acc or 0) * min(1, summary["attempted"] / 200) + 0.20 * (mock_last or 0))

kpi_row([
    ("Overall preparation", f"{prep}%", "Internal estimate, not a pass prediction", BLUE),
    ("Lessons completed", f"{summary['lessons_completed']}/{len(all_lessons)}", f"{lessons_pct}% of ECO tasks", TEAL),
    ("Questions attempted", summary["attempted"], f"Accuracy {acc}%" if acc is not None else "No attempts yet", VIOLET),
    ("Last mock score", f"{mock_last}%" if mock_last is not None else "-", f"{len(summary['mock_scores'])} mocks taken", GOLD),
    ("Active time this week", f"{summary['approx_minutes_week'] / 60:.1f} h", f"Target {hours_week:g} h · approximate", BLUE),
])
st.write("")

c1, c2 = st.columns([1.35, 1])
with c1:
    st.markdown("#### Domain mastery")
    rows = []
    for d in syl.get("domains", []):
        dl = [l for l in all_lessons if l["task_code"].startswith(d["code"] + ".")]
        done = sum(1 for l in dl if lp.get(l["slug"]) == "completed")
        rows.append({"Domain": f"{d['name']} ({d['weight']:g}%)", "Lessons %": round(100 * done / len(dl)) if dl else 0,
                     "Question accuracy %": summary["domain_accuracy"].get(d["code"], 0), "code": d["code"]})
    df = pd.DataFrame(rows)
    fig = go.Figure()
    fig.add_bar(name="Lessons completed %", x=df["Domain"], y=df["Lessons %"], marker_color=TEAL)
    fig.add_bar(name="Question accuracy %", x=df["Domain"], y=df["Question accuracy %"], marker_color=BLUE)
    fig.update_layout(barmode="group", yaxis_range=[0, 100])
    st.plotly_chart(plotly_layout(fig, 300), width="stretch")
with c2:
    st.markdown("#### Recommended next action")
    weak = questions.weak_tasks(user.id)
    nxt_lesson = next((l for l in all_lessons if lp.get(l["slug"]) != "completed"), None)
    if not exam_date:
        card("Set up your plan", "Answer the onboarding questions to generate your roadmap.")
    elif weak and weak[0]["accuracy"] < 65:
        w = weak[0]
        acc_txt = str(w["accuracy"]) + "% accuracy"
        card(f"Strengthen {w['task']}", f"{esc(w['title'])}<br>{pill(acc_txt, 'red')} "
             "Re-read the lesson, then try adaptive practice.")
    elif nxt_lesson:
        card(f"Continue: {nxt_lesson['task_code']}", esc(nxt_lesson["title"]))
    else:
        card("Take a mock exam", "You have completed all lessons. Test yourself under timed conditions.")
    b1, b2, b3 = st.columns(3)
    if b1.button("Learn", width="stretch"):
        st.switch_page("views/04_learning_modules.py")
    if b2.button("Practise", width="stretch"):
        st.switch_page("views/07_question_bank.py")
    if b3.button("Mock exam", width="stretch"):
        st.switch_page("views/08_mock_exams.py")

    st.markdown("#### Today")
    plan = planner.active_plan(user.id)
    today_items = [i for i in (plan or {}).get("items", []) if i["day"] == date.today()]
    if today_items:
        for i in today_items:
            st.markdown(f"{'✅' if i['done'] else '⬜'} **{esc(i['title'])}** · {i['minutes']} min")
    else:
        st.caption("No study items scheduled today.")
    st.markdown(f"**Flashcards due:** {fc['due_today']} · **Revision reminders:** {pva.get('missed', 0)} missed plan item(s)")

c3, c4 = st.columns([1.35, 1])
with c3:
    st.markdown("#### Weekly study progress")
    dm = summary["daily_minutes"]
    days = pd.date_range(end=pd.Timestamp(date.today()), periods=14).date
    dfw = pd.DataFrame({"Day": days, "Minutes": [dm.get(d, 0) for d in days]})
    fig = px.bar(dfw, x="Day", y="Minutes", color_discrete_sequence=[VIOLET])
    st.plotly_chart(plotly_layout(fig, 250), width="stretch")
    st.caption(analytics.ACTIVE_TIME_LABEL)
with c4:
    st.markdown("#### Weakest topics")
    if weak:
        for w in weak[:5]:
            st.markdown(f"**{w['task']}** {esc(w['title'])}", unsafe_allow_html=True)
            st.markdown(bar(w["accuracy"], DOMAIN_COLORS.get(w["task"][:2], BLUE)) +
                        f"<span class='pm-muted'>{w['accuracy']}% · {w['attempts']} attempts</span>", unsafe_allow_html=True)
    else:
        st.caption("Answer at least two questions per task to see weak topics.")
    st.markdown("#### Recent activity")
    for r in summary["recent"][:6]:
        st.markdown(f"<span class='pm-muted'>{local(r['at']):%d %b %H:%M}</span> · {esc(r['event'].replace('_', ' '))}",
                    unsafe_allow_html=True)

if plan:
    st.markdown("#### Study calendar (next 14 days)")
    upcoming = [i for i in plan["items"] if 0 <= (i["day"] - date.today()).days < 14]
    if upcoming:
        dfc = pd.DataFrame(upcoming)
        dfc["Phase"] = dfc["phase_name"]
        fig = px.scatter(dfc, x="day", y="Phase", size="minutes", color="Phase", hover_data=["title"],
                         color_discrete_sequence=[BLUE, TEAL, VIOLET, GOLD])
        st.plotly_chart(plotly_layout(fig, 260), width="stretch")
