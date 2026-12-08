import pandas as pd
import plotly.express as px
import streamlit as st

from pmp.services import questions as Q
from pmp.services.content import lessons, task_index
from pmp.ui.session import guard, local
from pmp.ui.theme import esc, hero, kpi_row, pill, plotly_layout

user = guard("notes.own", "mistake_notebook")
hero("Mistake Notebook", "Every wrong answer is saved here automatically. Learn why, then fix the pattern.")

ms = Q.mistakes(user.id)
if not ms:
    st.success("No mistakes recorded yet. Wrong answers from practice and mock exams appear here automatically.")
    st.stop()

tidx = task_index()
les = {l["task_code"]: l for l in lessons()}
df = pd.DataFrame([{"task": m["q"]["task_code"], "category": m["category"] or "Uncategorised", "at": m["at"]} for m in ms])
kpi_row([
    ("Mistakes", len(ms), "", "#D64545"),
    ("Categorised", int((df["category"] != "Uncategorised").sum()), "", "#12A89D"),
    ("Distinct tasks", df["task"].nunique(), "", "#3157D5"),
    ("Most frequent task", df["task"].mode()[0], tidx.get(df["task"].mode()[0], {}).get("title", "")[:30], "#7856D8"),
])
c1, c2 = st.columns(2)
c1.plotly_chart(plotly_layout(px.bar(df["task"].value_counts().reset_index(), x="task", y="count", title="By ECO task"), 250),
                width="stretch")
c2.plotly_chart(plotly_layout(px.pie(df, names="category", hole=0.5, title="By mistake type"), 250), width="stretch")

f1, f2 = st.columns(2)
ft = f1.multiselect("Filter by task", sorted(df["task"].unique()))
fc = f2.multiselect("Filter by category", Q.MISTAKE_CATEGORIES + ["Uncategorised"])
seen = set()
for m in ms:
    q = m["q"]
    cat = m["category"] or "Uncategorised"
    if (ft and q["task_code"] not in ft) or (fc and cat not in fc):
        continue
    txt = {o["key"]: o["text"] for o in q["options"]}
    with st.expander(f"{local(m['at']):%d %b %H:%M} · {q['qid']} · {q['task_code']} · {cat}"):
        st.markdown(pill(q["topic"], "grey") + pill(q["approach"], "teal"), unsafe_allow_html=True)
        st.markdown(f"**{esc(q['stem'])}**")
        for k, v in txt.items():
            st.markdown(f"- {'✔' if k in q['correct'] else '✘' if k in m['selected'] else '·'} **{k}.** {esc(v)}")
        for k in m["selected"]:
            if k not in q["correct"]:
                st.markdown(f"**Why your answer ({k}) is wrong:** {q['option_explanations'].get(k, '')}")
        st.markdown(f"**Correct answer:** {q['explanation']}")
        st.caption(f"You took {m['seconds']} s · confidence: {m['confidence'] or 'n/a'}")
        with st.form(f"mc{m['attempt_id']}"):
            cat_new = st.selectbox("Why did I get it wrong?", Q.MISTAKE_CATEGORIES,
                                   index=Q.MISTAKE_CATEGORIES.index(m["category"]) if m["category"] in Q.MISTAKE_CATEGORIES else 0)
            com = st.text_area("My note", m["comment"])
            if st.form_submit_button("Save"):
                Q.categorise_mistake(user.id, m["attempt_id"], cat_new, com)
                st.rerun()
        l = les.get(q["task_code"])
        b1, b2 = st.columns(2)
        if l and b1.button(f"Study lesson {q['task_code']}", key=f"ls{m['attempt_id']}"):
            st.session_state["lesson_slug"] = l["slug"]
            st.switch_page("views/04_learning_modules.py")
        if b2.button("Practise this task again", key=f"pr{m['attempt_id']}"):
            st.session_state["qb_task_filter"] = [q["task_code"]]
            st.session_state.pop("qb", None)
            st.switch_page("views/07_question_bank.py")
        if st.button("☆ Bookmark / unbookmark question", key=f"bm{m['attempt_id']}"):
            st.toast("Bookmarked" if Q.toggle_bookmark(user.id, q["id"]) else "Bookmark removed")
