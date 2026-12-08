import streamlit as st

from pmp.services import analytics, questions
from pmp.services.content import current_syllabus, lessons, task_index
from pmp.ui.session import guard
from pmp.ui.theme import DOMAIN_COLORS, esc, hero, note, pill

user = guard("learn.view", "learning")
hero("Learning Modules", "One in-depth lesson for every task in the PMI Exam Content Outline")

all_lessons = lessons()
lp = analytics.lesson_progress(user.id)
tidx = task_index()
syl = current_syllabus()

c1, c2 = st.columns([1, 2.6])
with c1:
    dom = st.radio("Domain", [d["code"] for d in syl["domains"]],
                   format_func=lambda c: next(f"{d['name']} ({d['weight']:g}%)" for d in syl["domains"] if d["code"] == c))
    dl = [l for l in all_lessons if l["task_code"].startswith(dom + ".")]
    labels = {l["slug"]: f"{'✅ ' if lp.get(l['slug']) == 'completed' else ''}{l['task_code']} {l['title']}" for l in dl}
    default = st.session_state.get("lesson_slug")
    idx = [l["slug"] for l in dl].index(default) if default in labels else 0
    slug = st.radio("Lesson", list(labels), index=idx, format_func=labels.get, label_visibility="collapsed")
    st.session_state["lesson_slug"] = slug
    done = sum(1 for l in all_lessons if lp.get(l["slug"]) == "completed")
    st.progress(done / max(len(all_lessons), 1), text=f"{done}/{len(all_lessons)} lessons completed")

les = next(l for l in all_lessons if l["slug"] == slug)
b = les["body"]
t = tidx.get(les["task_code"], {})
if lp.get(slug) is None and user.role != "auditor":
    analytics.mark_lesson(user.id, slug, "opened")

with c2:
    color = {"D1": "blue", "D2": "teal", "D3": "violet"}[les["task_code"][:2]]
    st.markdown(f"{pill(les['task_code'], color)}{pill(t.get('domain_name', ''), 'grey')}{pill('ECO July 2026', 'gold')}",
                unsafe_allow_html=True)
    st.markdown(f"## {esc(les['title'])}")
    st.markdown(f"> **In one sentence:** {b['definition']}")

    tabs = st.tabs(["Explanation", "How to apply", "Approaches", "Exam mindset", "Revision", "ECO mapping"])
    with tabs[0]:
        st.markdown(b["explanation"])
        st.markdown(f"**Why it matters.** {b['why']}")
        st.markdown(f"**When to apply it.** {b['when']}")
        st.markdown("##### Key terminology")
        for k, v in b.get("terms", {}).items():
            st.markdown(f"- **{k}** - {v}")
    with tabs[1]:
        st.markdown(f"**How.** {b['how']}")
        st.markdown("##### Step by step")
        for i, s_ in enumerate(b["steps"], 1):
            st.markdown(f"{i}. {s_}")
        st.markdown("##### Workplace example")
        st.info(b["example"])
        st.markdown("##### Real-life project scenario")
        st.success(b["scenario"])
        c_a, c_b = st.columns(2)
        with c_a:
            st.markdown("##### Relevant project documents")
            for d in b["documents"]:
                st.markdown(f"- {d}")
        with c_b:
            st.markdown("##### Roles and responsibilities")
            for r in b["roles"]:
                st.markdown(f"- {r}")
    with tabs[2]:
        for name, key, col in [("Predictive", "predictive", "#3157D5"), ("Agile", "agile", "#12A89D"), ("Hybrid", "hybrid", "#7856D8")]:
            st.markdown(f'<div class="pm-card" style="border-left:5px solid {col}"><h4>{name}</h4>{esc(b[key])}</div>',
                        unsafe_allow_html=True)
    with tabs[3]:
        st.markdown(f"**PMP exam mindset.** {b['mindset']}")
        st.markdown("##### Common mistakes")
        for m in b["mistakes"]:
            st.markdown(f"- {m}")
        st.markdown("##### Exam traps")
        for m in b["traps"]:
            st.markdown(f"- ⚠️ {m}")
    with tabs[4]:
        st.markdown("##### Key takeaways")
        for m in b["takeaways"]:
            st.markdown(f"- {m}")
        st.markdown("##### Quick revision notes")
        for m in b["revision"]:
            st.markdown(f"- {m}")
    with tabs[5]:
        st.markdown(f"**ECO task {les['task_code']}: {esc(t.get('title', ''))}**")
        for e in t.get("enablers", []):
            st.markdown(f"- `{e['code']}` {esc(e['text'])}")
        st.markdown("**Related PMBOK 8 sections** (your book, PDF page numbers)")
        for r in b.get("pmbok_refs", []):
            st.markdown(f"- {r['section']} · PDF pp. {r['pdf_pages']}")
        note("PMBOK references are reading pointers. The exam is based on the ECO, not one book.")

    st.markdown("##### Related questions")
    rel = questions.filter_questions(user.id, tasks=[les["task_code"]])
    st.caption(f"{len(rel)} question(s) mapped to this task ({sum(1 for q in rel if q['review_status'] in ('approved', 'published'))} approved).")
    cc1, cc2 = st.columns(2)
    if cc1.button("Practise this task", icon=":material/quiz:", width="stretch"):
        st.session_state["qb_task_filter"] = [les["task_code"]]
        st.switch_page("views/07_question_bank.py")
    if user.role != "auditor":
        if lp.get(slug) != "completed":
            if cc2.button("Mark lesson complete", type="primary", icon=":material/check_circle:", width="stretch"):
                analytics.mark_lesson(user.id, slug, "completed")
                st.rerun()
        else:
            cc2.success("Lesson completed")
    st.caption(f"Lesson version {les['version']} · original content written for PMP Mastery · not reviewed by PMI")
