import streamlit as st

from pmp.services import questions
from pmp.services.content import task_index
from pmp.services.visuals import visuals
from pmp.ui.session import guard
from pmp.ui.theme import esc, hero, pill

user = guard("learn.view", "visual_learning")
hero("Visual Learning", "Original diagrams that explain the hardest PMP ideas at a glance")

vs = visuals()
tidx = task_index()
cols = st.columns([1, 3])
with cols[0]:
    key = st.radio("Diagram", [v["key"] for v in vs], format_func=lambda k: next(v["title"] for v in vs if v["key"] == k))
v = next(x for x in vs if x["key"] == key)
with cols[1]:
    t = tidx.get(v["task"], {})
    st.markdown(f"## {esc(v['title'])}")
    st.markdown(pill(v["task"], "blue") + pill(t.get("title", ""), "grey"), unsafe_allow_html=True)
    st.graphviz_chart(v["dot"], width="stretch")
    st.markdown(f"**In plain English.** {v['explain']}")
    st.markdown("**Important terms:** " + ", ".join(v["terms"]))
    st.info(f"**Real-life example.** {v['example']}")
    rel = questions.filter_questions(user.id, tasks=[v["task"]])
    st.caption(f"{len(rel)} related practice question(s) for {v['task']}.")
    if rel and st.button("Practise related questions", icon=":material/quiz:"):
        st.session_state["qb_task_filter"] = [v["task"]]
        st.switch_page("views/07_question_bank.py")
