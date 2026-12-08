import pandas as pd
import plotly.express as px
import streamlit as st

from pmp.services import syllabus
from pmp.services.content import current_syllabus
from pmp.ui.session import guard
from pmp.ui.theme import BLUE, TEAL, VIOLET, esc, hero, kpi_row, note, pill, plotly_layout

user = guard("learn.view", "syllabus")
syl = current_syllabus()
hero("PMP Syllabus", f"{syl['title']}")

fmt = syl["exam_format"]
kpi_row([
    ("Questions", fmt.get("total_questions"), f"{fmt.get('scored_questions')} scored · {fmt.get('pretest_questions')} pretest", BLUE),
    ("Time", f"{fmt.get('minutes')} min", "Two 10-minute breaks", TEAL),
    ("Domains / tasks", f"3 / {sum(len(d['tasks']) for d in syl['domains'])}",
     f"{sum(len(t['enablers']) for d in syl['domains'] for t in d['tasks'])} enablers", VIOLET),
    ("Effective", syl["effective_date"].strftime("%d %b %Y"), "Updated exam launch", BLUE),
])
st.write("")

t_outline, t_format, t_frameworks, t_versions, t_coverage, t_source = st.tabs(
    ["Domains, tasks & enablers", "Exam format", "ECO vs PMBOK frameworks", "Version comparison", "Coverage check", "Sources"])

with t_outline:
    c1, c2 = st.columns([1, 2])
    with c1:
        df = pd.DataFrame([{"Domain": d["name"], "Weight": d["weight"]} for d in syl["domains"]])
        fig = px.pie(df, names="Domain", values="Weight", hole=0.55, color_discrete_sequence=[BLUE, TEAL, VIOLET])
        st.plotly_chart(plotly_layout(fig, 300), width="stretch")
        st.caption(fmt.get("approach_mix", ""))
    with c2:
        for d in syl["domains"]:
            st.markdown(f"### Domain {d['code'][1:]} · {d['name']} {pill(str(int(d['weight'])) + '%', 'blue')}",
                        unsafe_allow_html=True)
            for t in d["tasks"]:
                with st.expander(f"{t['code']}  {t['title']}"):
                    for e in t["enablers"]:
                        st.markdown(f"- `{e['code']}` {esc(e['text'])}")
    note("Enablers are PMI's illustrative examples, not an exhaustive list. Questions on every exam cover all tasks.")

with t_format:
    st.markdown(f"**Breaks:** {fmt.get('breaks')}")
    st.markdown(f"**Approach mix:** {fmt.get('approach_mix')}")
    st.markdown(f"**Retakes:** {fmt.get('retake_policy')}")
    st.markdown("**Item types**")
    for it in fmt.get("item_types", []):
        st.markdown(f"- {it}")
    st.caption(f"Source: {fmt.get('page_ref', '')}")

with t_frameworks:
    st.markdown("""
| Framework | What it is | Used for | Example |
|---|---|---|---|
| **ECO domains & tasks** | PMI's exam blueprint (People 33%, Process 41%, Business Environment 26%; 26 tasks) | What the exam tests and in what proportion | D3.T5 Plan and manage risk |
| **PMBOK 8 performance domains** | 7 domains in the PMBOK Guide 8th ed.: Governance, Scope, Schedule, Finance, Stakeholders, Resources, Risk | How the body of knowledge is organised | Risk Performance Domain |
| **PMBOK 8 principles** | 6 principles (holistic view, value, quality, accountable leader, sustainability, empowered culture) | Behaviours and mindset | Focus on Value |
| **Process groups / focus areas** | Initiating, Planning, Executing, Monitoring & Controlling, Closing - reintroduced in PMBOK 8 as *focus areas* | Logical grouping of project activities | Planning focus area |
| **Methodologies / approaches** | Predictive, adaptive (agile), hybrid; frameworks such as Scrum, Kanban | How work is delivered | Scrum sprints |
""")
    note("Do not confuse them: the exam is written against the ECO, not against any single book. "
         "PMBOK chapters are mapped to ECO tasks in the Book Workspace, but they are different structures.")

with t_versions:
    vs = syllabus.versions()
    st.dataframe(pd.DataFrame([{"Code": v["code"], "Title": v["title"], "Effective": v["effective_date"], "Status": v["status"],
                                "Verification": v["source"].get("verification", "Verified from PMI PDF")} for v in vs]),
                 hide_index=True, width="stretch")
    codes = [v["code"] for v in vs]
    c1, c2 = st.columns(2)
    old = c1.selectbox("Old version", codes, index=0)
    new = c2.selectbox("New version", codes, index=len(codes) - 1)
    if old != new:
        cmp = syllabus.compare(old, new)
        w = pd.DataFrame(cmp["weights"])
        st.markdown("**Domain weights**")
        st.dataframe(w, hide_index=True)
        tasks = cmp["tasks"]
        counts = pd.Series([t["status"] for t in tasks]).value_counts().to_dict()
        st.markdown(" ".join(pill(f"{k}: {v}", {"added": "teal", "removed": "red", "modified": "gold", "unchanged": "grey"}[k])
                             for k, v in counts.items()), unsafe_allow_html=True)
        st.dataframe(pd.DataFrame([{
            "Status": t["status"], "Old task": f"{t['old']['code']} {t['old']['title']} ({t['old']['domain']})" if t["old"] else "",
            "New task": f"{t['new']['code']} {t['new']['title']} ({t['new']['domain']})" if t["new"] else "",
            "Similarity": t["similarity"], "Moved domain": t["moved_domain"]} for t in tasks]),
            hide_index=True, width="stretch", height=420)
        st.caption("Matching is by title similarity and is a starting point for human review, not an official PMI mapping. "
                   "The 2021 outline was not re-verified (PMI no longer serves it).")

with t_coverage:
    cov = pd.DataFrame(syllabus.coverage())
    complete = int(cov["complete"].sum())
    st.markdown(f"**{complete} of {len(cov)} tasks fully covered.** A task counts as covered only when it has a published "
                "lesson, mapped enablers, questions, at least 5 *approved* questions and flashcards.")
    st.dataframe(cov, hide_index=True, width="stretch", height=520)
    if complete < len(cov):
        st.warning("Syllabus coverage is NOT complete. Main gap: questions are still in draft and need review/approval "
                   "by an Admin before they count.")

with t_source:
    src = syl["source"]
    for k, v in src.items():
        if isinstance(v, list):
            st.markdown(f"**{k.replace('_', ' ').title()}**")
            for x in v:
                st.markdown(f"- {x}")
        else:
            st.markdown(f"**{k.replace('_', ' ').title()}:** {v}")
