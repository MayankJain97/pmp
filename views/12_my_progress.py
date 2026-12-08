import json

import pandas as pd
import plotly.express as px
import streamlit as st

from pmp.services import analytics, flashcards, mocks
from pmp.services.content import current_syllabus, lessons, task_index
from pmp.services.questions import weak_tasks
from pmp.ui.session import guard
from pmp.ui.theme import BLUE, TEAL, hero, kpi_row, note, plotly_layout

user = guard("progress.own", "my_progress")
hero("My Progress", "Only you (and administrators you authorised) can see this page's data")

sm = analytics.user_summary(user.id)
lp = analytics.lesson_progress(user.id)
fc = flashcards.stats(user.id)
kpi_row([
    ("Questions", sm["attempted"], f"{sm['correct']} correct", BLUE),
    ("Accuracy", f"{sm['accuracy']}%" if sm["accuracy"] is not None else "-", "", TEAL),
    ("Lessons completed", sm["lessons_completed"], f"of {len(lessons())}", "#7856D8"),
    ("Mocks completed", len(sm["mock_scores"]), "", "#F2B84B"),
    ("Approx. active time", f"{sm['approx_minutes_total'] / 60:.1f} h", "estimate", BLUE),
])
st.caption(analytics.ACTIVE_TIME_LABEL)

c1, c2 = st.columns(2)
with c1:
    st.markdown("##### Accuracy by domain")
    syl = current_syllabus()
    d = pd.DataFrame([{"Domain": x["name"], "Accuracy": sm["domain_accuracy"].get(x["code"], 0),
                       "Attempts": sm["domain_attempts"].get(x["code"], 0)} for x in syl["domains"]])
    st.plotly_chart(plotly_layout(px.bar(d, x="Domain", y="Accuracy", text="Attempts", range_y=[0, 100]), 280), width="stretch")
with c2:
    st.markdown("##### Mock exam trend")
    if sm["mock_scores"]:
        st.plotly_chart(plotly_layout(px.line(pd.DataFrame(sm["mock_scores"]), x="at", y="score", markers=True, range_y=[0, 100]), 280),
                        width="stretch")
    else:
        st.caption("No mock exams completed yet.")
c3, c4 = st.columns(2)
with c3:
    st.markdown("##### Questions per day")
    if sm["attempts_by_day"]:
        s = pd.Series(sm["attempts_by_day"]).sort_index()
        st.plotly_chart(plotly_layout(px.bar(x=s.index, y=s.values, labels={"x": "Day", "y": "Questions"}), 250), width="stretch")
    else:
        st.caption("No attempts yet.")
with c4:
    st.markdown("##### Weakest tasks")
    w = weak_tasks(user.id, min_attempts=1, top=8)
    if w:
        st.dataframe(pd.DataFrame(w), hide_index=True, width="stretch")
    else:
        st.caption("Not enough data yet.")

st.markdown("##### Lesson status by task")
tidx = task_index()
st.dataframe(pd.DataFrame([{"Task": l["task_code"], "Title": l["title"], "Status": lp.get(l["slug"], "not started")} for l in lessons()]),
             hide_index=True, width="stretch", height=300)
st.markdown(f"##### Flashcards\nNew {fc['new']} · Learning {fc['learning']} · Review {fc['review']} · Difficult {fc['difficult']} · Mastered {fc['mastered']}")

st.markdown("##### Progress report")
rep = {"summary": {k: v for k, v in sm.items() if k not in {"recent", "daily_minutes", "attempts_by_day"}},
       "mock_history": mocks.history(user.id), "weak_tasks": w, "lessons": lp}
if st.download_button("Download my progress report (JSON)", json.dumps(rep, default=str, indent=1), "pmp_progress_report.json"):
    from pmp.db import session_scope
    from pmp.services.audit import track

    with session_scope() as s:
        track(s, user.id, "download", "my_progress", what="progress_report")
note("Readiness figures are internal estimates, not official PMI scores or pass guarantees.")
