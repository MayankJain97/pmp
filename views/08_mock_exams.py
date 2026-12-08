import time
from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st

from pmp.services import mocks
from pmp.services.content import current_syllabus, task_index
from pmp.ui.session import guard, local, safe
from pmp.ui.theme import BLUE, NAVY, esc, hero, kpi_row, note, pill, plotly_layout

user = guard("mock.take", "mock_exams")
S = st.session_state
tidx = task_index()
_fmt = current_syllabus().get("exam_format", {})
_pace = round(_fmt.get("minutes", 240) * 60 / max(_fmt.get("total_questions", 180), 1))  # seconds per question


def section_bounds(n: int, full: bool) -> list[tuple[int, int]]:
    """Three sections separated by two breaks (PMI format) for full mocks; one section otherwise."""
    if not full or n < 6:
        return [(0, n)]
    a, b = n // 3, 2 * n // 3
    return [(0, a), (a, b), (b, n)]


def show_report(rep: dict, attempt_id: int) -> None:
    kpi_row([
        ("Score", f"{rep['score_pct']}%", f"{rep['correct']}/{rep['total']} correct", BLUE),
        ("Unanswered", rep["unanswered"], "counted as incorrect", "#F2B84B"),
        ("Avg time / answered question", f"{rep['avg_seconds']} s", f"exam pace ≈ {_pace} s", "#12A89D"),
        ("Total time", f"{rep['total_minutes']} min", "", "#7856D8"),
    ])
    note(rep["note"])
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("##### Domain analysis")
        d = pd.DataFrame([{"Domain": k, **v} for k, v in rep["domains"].items()])
        if not d.empty:
            st.plotly_chart(plotly_layout(px.bar(d, x="Domain", y="pct", range_y=[0, 100], text="pct"), 260), width="stretch")
    with c2:
        st.markdown("##### Task analysis")
        t = pd.DataFrame([{"Task": k, "Title": tidx.get(k, {}).get("title", ""), **v} for k, v in rep["tasks"].items()])
        st.dataframe(t.sort_values("pct"), hide_index=True, width="stretch", height=260)
    st.markdown("##### What to revise next")
    if not rep["recommendations"]:
        st.caption("No weak tasks in this exam.")
    for r in rep["recommendations"]:
        st.markdown(f"- **{r['task']} {esc(r['title'])}** - {r['accuracy']}% correct. Re-study the lesson, then practise this task.")
    st.markdown("##### Incorrect answers")
    att = mocks.get_attempt(user.id, attempt_id)
    byq = {q["qid"]: q for q in att["questions"]}
    for w in rep["wrong"]:
        q = byq.get(w["qid"])
        if not q:
            continue
        txt = {o["key"]: o["text"] for o in q["options"]}
        with st.expander(f"{w['qid']} · {w['task']} · {'unanswered' if w['unanswered'] else 'you chose ' + ', '.join(w['selected'])}"):
            st.markdown(f"**{esc(q['stem'])}**")
            for k, v in txt.items():
                st.markdown(f"- {'✔' if k in q['correct'] else '✘' if k in w['selected'] else '·'} **{k}.** {esc(v)}")
            if w["selected"]:
                for k in w["selected"]:
                    if k not in q["correct"]:
                        st.markdown(f"**Why {k} is wrong:** {q['option_explanations'].get(k, '')}")
            st.markdown(f"**Why {', '.join(q['correct'])} is best:** {q['explanation']}")
            st.caption(f"Concept to revise: {q['topic']} · lesson for {q['task_code']}")


# ---------------------------------------------------------------- exam in progress
if "mock" in S:
    m = S["mock"]
    att = mocks.get_attempt(user.id, m["id"])
    qs = att["questions"]
    n = len(qs)
    secs = section_bounds(n, att["full_format"])
    if att["submitted_at"]:
        hero("Mock exam report", att["exam"])
        show_report(att["report"], m["id"])
        if st.button("Back to mock exams", type="primary"):
            S.pop("mock")
            st.rerun()
        st.stop()

    if m.get("on_break"):
        hero("Break", "10-minute break. You cannot return to the previous section after the break.")
        left = int(600 - (time.time() - m["break_start"]))
        st.metric("Break time remaining", f"{max(left, 0) // 60}:{max(left, 0) % 60:02d}")
        st.caption("In the real exam the clock pauses during scheduled breaks. Here the exam timer is also paused.")
        if st.button("End break and continue", type="primary"):
            m["paused"] += time.time() - m["break_start"]
            m["on_break"] = False
            m["section"] += 1
            m["i"] = secs[m["section"]][0]
            m["qstart"] = time.time()
            st.rerun()
        st.stop()

    lo, hi = secs[m["section"]]
    i = m["i"]
    q = qs[i]
    st.markdown(f"### {esc(att['exam'])}")

    @st.fragment(run_every=1)
    def clock():
        if att["timed"] and att["minutes"]:
            elapsed = time.time() - m["t0"] - m["paused"]
            left = int(att["minutes"] * 60 - elapsed)
            c = st.columns([3, 1.3], vertical_alignment="center")
            c[0].progress(min(1.0, (len(m["answers"])) / n), text=f"{len(m['answers'])}/{n} answered · section {m['section'] + 1} of {len(secs)}")
            lf = max(left, 0)
            colour = "#D64545" if lf < 300 else NAVY
            c[1].markdown(
                f'<div class="pm-kpi" style="padding:10px 14px;text-align:center"><div class="label">Time left</div>'
                f'<div style="font-size:1.45rem;font-weight:800;color:{colour};white-space:nowrap;font-variant-numeric:tabular-nums">'
                f'{lf // 3600}:{lf % 3600 // 60:02d}:{lf % 60:02d}</div></div>', unsafe_allow_html=True)
            if left <= 0:
                st.error("Time is up - submit your exam.")
        else:
            st.progress(len(m["answers"]) / n, text=f"{len(m['answers'])}/{n} answered (untimed)")

    clock()

    with st.container(border=True):
        st.markdown(f"**Question {i + 1} of {n}** " + (pill("marked for review", "gold") if q["id"] in m["marked"] else ""),
                    unsafe_allow_html=True)
        st.markdown(f'<div class="pm-q">{esc(q["stem"])}</div>', unsafe_allow_html=True)
        keys = [o["key"] for o in q["options"]]
        txt = {o["key"]: o["text"] for o in q["options"]}
        prev = m["answers"].get(str(q["id"]), [])
        if q["qtype"] == "multi":
            st.caption(f"Select {len(q['correct'])}.")
            sel = [k for k in keys if st.checkbox(f"{k}. {txt[k]}", value=k in prev, key=f"mk{q['id']}_{k}")]
        else:
            ch = st.radio("Answer", keys, index=keys.index(prev[0]) if prev else None,
                          format_func=lambda k: f"{k}. {txt[k]}", key=f"mk{q['id']}", label_visibility="collapsed")
            sel = [ch] if ch else []
        if sel != prev:
            m["answers"][str(q["id"])] = sel
            m["times"][str(q["id"])] = m["times"].get(str(q["id"]), 0) + (time.time() - m["qstart"])
            m["qstart"] = time.time()
            mocks.save_progress(user.id, m["id"], m["answers"], m["marked"], m["times"])

    def go(k):
        m["times"][str(q["id"])] = m["times"].get(str(q["id"]), 0) + (time.time() - m["qstart"])
        m["qstart"] = time.time()
        m["i"] = k

    c1, c2, c3, c4 = st.columns(4)
    if c1.button("◀ Previous", disabled=i <= lo, width="stretch"):
        go(i - 1)
        st.rerun()
    if c2.button("Next ▶", disabled=i >= hi - 1, width="stretch"):
        go(i + 1)
        st.rerun()
    if c3.button("Unmark review" if q["id"] in m["marked"] else "Mark for review", width="stretch"):
        if q["id"] in m["marked"]:
            m["marked"].remove(q["id"])
        else:
            m["marked"].append(q["id"])
        mocks.save_progress(user.id, m["id"], m["answers"], m["marked"], m["times"])
        st.rerun()

    with st.expander("Question navigator (this section)"):
        cols = st.columns(10)
        for k in range(lo, hi):
            qq = qs[k]
            lab = ("🟨" if qq["id"] in m["marked"] else "🟦" if str(qq["id"]) in m["answers"] else "⬜") + f" {k + 1}"
            if cols[(k - lo) % 10].button(lab, key=f"mn{k}"):
                go(k)
                st.rerun()
        st.caption("🟦 answered · 🟨 marked for review · ⬜ unanswered")

    unanswered = [k + 1 for k in range(lo, hi) if str(qs[k]["id"]) not in m["answers"]]
    last_section = m["section"] == len(secs) - 1
    with c4.popover("Submit exam" if last_section else "Finish section", width="stretch"):
        if unanswered:
            st.warning(f"{len(unanswered)} unanswered in this section: {unanswered[:20]}{'...' if len(unanswered) > 20 else ''}")
        if marked := [k + 1 for k in range(lo, hi) if qs[k]["id"] in m["marked"]]:
            st.info(f"Marked for review: {marked[:20]}")
        if last_section:
            st.write("Submit your exam now? This cannot be undone.")
            if st.button("Yes, submit", type="primary"):
                mocks.submit(user.id, m["id"], m["answers"], m["marked"], m["times"])
                st.rerun()
        else:
            st.write("After the break you cannot return to this section.")
            if st.button("Start 10-minute break", type="primary"):
                m["on_break"], m["break_start"] = True, time.time()
                st.rerun()
    st.stop()

# ---------------------------------------------------------------- exam picker
hero("Mock Exams", "Timed simulations in the current PMI format: 180 questions, 240 minutes, two 10-minute breaks")
ex = mocks.exams()
c1, c2 = st.columns([1.3, 1])
with c1:
    choice = st.selectbox("Choose an exam", ex, format_func=lambda e: f"{e['name']} · {e['num_questions']} Q · "
                          f"{(str(e['minutes']) + ' min') if e['timed'] else 'untimed'}")
    include_drafts = st.toggle("Include draft (unreviewed) questions", value=True)
    st.caption("Full mocks follow the ECO domain weights (People 33%, Process 41%, Business Environment 26%).")
    if st.button("Start exam", type="primary", icon=":material/play_arrow:"):
        res = safe(mocks.start, user.id, choice["id"], include_drafts)
        if res:
            aid, warn = res
            if warn:
                st.session_state["mock_warn"] = warn
            S["mock"] = {"id": aid, "i": 0, "answers": {}, "marked": [], "times": {}, "t0": time.time(), "paused": 0.0,
                         "qstart": time.time(), "section": 0, "on_break": False}
            st.rerun()
    if w := S.pop("mock_warn", None):
        st.warning(w)
with c2:
    st.markdown("##### Exam rules (simulated)")
    st.markdown("- Countdown timer and question navigator\n- Mark questions for review\n- Warning before submitting with unanswered questions\n"
                "- Full mocks: two 10-minute breaks; no going back to a finished section\n- Detailed report with domain, task and time analysis")
hist = mocks.history(user.id)
if hist:
    st.markdown("#### Your mock history")
    df = pd.DataFrame(hist)
    st.dataframe(df, hide_index=True, width="stretch")
    done = [h for h in hist if h["submitted"]]
    if done:
        rid = st.selectbox("Open report", done, format_func=lambda h: f"{h['exam']} · {local(h['submitted']):%d %b %Y %H:%M} · {h['score']}%")
        if st.toggle("Show report"):
            show_report(mocks.get_attempt(user.id, rid["id"])["report"], rid["id"])
