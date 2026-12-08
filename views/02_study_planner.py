from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from pmp.db import session_scope
from pmp.models import User
from pmp.services import planner
from pmp.ui.session import guard
from pmp.ui.theme import BLUE, GOLD, TEAL, VIOLET, esc, hero, kpi_row, note, plotly_layout

user = guard("planner.own", "planner")
hero("Study Planner", "A personalised 8-phase roadmap to your exam date")

with session_scope() as s:
    u = s.get(User, user.id)
    prof = {"exam": u.target_exam_date, "hours": u.hours_per_week, "days": u.study_days, "session": u.session_minutes,
            "level": u.knowledge_level, "prev": u.previous_prep, "lang": u.language, "onboarded": u.onboarded}

with st.expander("Onboarding and plan settings", expanded=not prof["onboarded"]):
    with st.form("onboard"):
        c1, c2, c3 = st.columns(3)
        exam = c1.date_input("Target exam date", value=prof["exam"] or date.today() + timedelta(days=90),
                             min_value=date.today() + timedelta(days=7))
        hours = c2.number_input("Study hours per week", 1.0, 60.0, float(prof["hours"]), 0.5)
        session = c3.number_input("Preferred session length (min)", 20, 240, int(prof["session"]), 10)
        days = st.multiselect("Preferred study days", planner.DAY_NAMES, default=prof["days"])
        c4, c5, c6 = st.columns(3)
        level = c4.selectbox("Current PMP knowledge", ["beginner", "intermediate", "advanced"],
                             index=["beginner", "intermediate", "advanced"].index(prof["level"]))
        prev = c5.text_input("Previous PMP preparation", prof["prev"], placeholder="e.g., 35-hour course done")
        lang = c6.selectbox("Language", ["English"], help="Content is currently available in English only.")
        st.caption("Diagnostic result: take the 20-question quick check in Mock Exams; the planner schedules it on day 1.")
        if st.form_submit_button("Save and generate my plan", type="primary"):
            if not days:
                st.error("Pick at least one study day.")
            else:
                with session_scope() as s:
                    uu = s.get(User, user.id)
                    uu.target_exam_date, uu.hours_per_week, uu.session_minutes = exam, hours, int(session)
                    uu.study_days, uu.knowledge_level, uu.previous_prep, uu.language = days, level, prev, lang
                    uu.onboarded = True
                planner.create_plan(user.id)
                st.success("Your plan was generated.")
                st.rerun()

plan = planner.active_plan(user.id)
if not plan:
    st.info("Complete onboarding above to generate your plan.")
    st.stop()

items = pd.DataFrame(plan["items"])
pva = planner.planned_vs_actual(user.id)
kpi_row([
    ("Plan items", len(items), f"{int(items['done'].sum())} done", BLUE),
    ("Due so far", pva["due"], f"{pva['done']} completed", TEAL),
    ("Missed", pva["missed"], "Use 'Recover missed sessions'", GOLD),
    ("Planned vs actual", f"{pva['planned_minutes']} / {pva['actual_minutes']} min", "to date", VIOLET),
])
st.write("")

if pva["missed"]:
    if st.button(f"Recover {pva['missed']} missed session(s)", icon=":material/restart_alt:"):
        moved = planner.redistribute_missed(user.id)
        st.success(f"Moved {moved} item(s) onto upcoming study days without exceeding 125% of your session length. "
                   f"{pva['missed'] - moved} could not be placed without overloading you - consider extending your exam date.")
        st.rerun()

t_week, t_phase, t_month, t_final = st.tabs(["This week", "Roadmap by phase", "Monthly milestones", "Final 7 days & 24 hours"])
with t_week:
    start = date.today() - timedelta(days=date.today().weekday())
    wk = [i for i in plan["items"] if start <= i["day"] < start + timedelta(days=7)]
    if not wk:
        st.caption("Nothing scheduled this week.")
    for it in wk:
        c1, c2, c3 = st.columns([5, 1.2, 1])
        c1.markdown(f"**{it['day']:%a %d %b}** · {esc(it['title'])}  \n<span class='pm-muted'>Phase {it['phase']}: "
                    f"{esc(it['phase_name'])} · planned {it['minutes']} min</span>", unsafe_allow_html=True)
        mins = c2.number_input("Actual min", 0, 600, it["actual_minutes"] or it["minutes"], key=f"m{it['id']}",
                               label_visibility="collapsed")
        done = c3.checkbox("Done", it["done"], key=f"d{it['id']}")
        if done != it["done"] or (done and mins != it["actual_minutes"]):
            planner.mark_item(user.id, it["id"], done, int(mins) if done else 0)
            st.rerun()
with t_phase:
    ph = items.groupby(["phase", "phase_name"]).agg(start=("day", "min"), end=("day", "max"),
                                                    items=("id", "count"), done=("done", "sum")).reset_index()
    ph["end"] = ph["end"] + timedelta(days=1)
    fig = px.timeline(ph, x_start="start", x_end="end", y="phase_name", color="phase_name",
                      color_discrete_sequence=[BLUE, TEAL, VIOLET, GOLD, "#10213A", "#5B8DEF", "#3CC5B8", "#9A6A0B"])
    fig.update_yaxes(autorange="reversed", title="")
    fig.update_layout(showlegend=False)
    st.plotly_chart(plotly_layout(fig, 360), width="stretch")
    st.dataframe(ph.rename(columns={"phase_name": "Phase"}), hide_index=True, width="stretch")
with t_month:
    items["month"] = pd.to_datetime(items["day"]).dt.to_period("M").astype(str)
    m = items.groupby("month").agg(items=("id", "count"), done=("done", "sum"), minutes=("minutes", "sum"),
                                   phases=("phase_name", lambda x: ", ".join(sorted(set(x))))).reset_index()
    st.dataframe(m, hide_index=True, width="stretch")
with t_final:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("##### Final seven-day revision plan")
        for d, t in planner.FINAL_7_DAYS:
            st.markdown(f"**{d}** - {t}")
    with c2:
        st.markdown("##### Final 24-hour checklist")
        for i, t in enumerate(planner.FINAL_24H):
            st.checkbox(t, key=f"f24_{i}")
note("Readiness indicators in this portal are internal estimates, not official PMI scores or guaranteed pass predictions.")
