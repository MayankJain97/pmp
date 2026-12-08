import time

import streamlit as st

from pmp.services import questions as Q
from pmp.services.content import current_syllabus, task_index
from pmp.ui.session import guard
from pmp.ui.theme import esc, hero, kpi_row, note, pill

user = guard("questions.practice", "question_bank")
hero("Question Bank", "Original scenario questions mapped to every ECO task")

counts = Q.status_counts()
kpi_row([
    ("Generated (original)", counts["generated"], f"target {counts['target']:,} - not yet reached", "#3157D5"),
    ("Draft", counts["draft"], "awaiting review", "#F2B84B"),
    ("Reviewed", counts["reviewed"], "", "#7856D8"),
    ("Approved / published", counts["approved"] + counts["published"], f"{counts['rejected']} rejected", "#12A89D"),
    ("Imported", counts["imported"], "kept separate from originals", "#10213A"),
])
st.write("")

tidx = task_index()
syl = current_syllabus()
S = st.session_state

if "qb" not in S or S.get("qb_reset"):
    S.pop("qb_reset", None)
    with st.container(border=True):
        st.markdown("#### Build a practice set")
        c1, c2, c3 = st.columns(3)
        mode = c1.selectbox("Mode", ["Random", "Topic-wise", "Domain-wise", "Adaptive", "Weak topics", "Review incorrect",
                                     "Bookmarked", "Unseen"])
        n = c2.slider("Number of questions", 5, 60, 10)
        timing = c3.selectbox("Timing", ["Untimed", "Timed (~76 s per question, exam pace)"])
        f1, f2, f3, f4 = st.columns(4)
        doms = f1.multiselect("Domain", [d["code"] for d in syl["domains"]],
                              format_func=lambda c: next(d["name"] for d in syl["domains"] if d["code"] == c))
        default_tasks = S.pop("qb_task_filter", [])
        tasks = f2.multiselect("Task", list(tidx), default=default_tasks, format_func=lambda c: f"{c} {tidx[c]['title']}")
        diff = f3.multiselect("Difficulty", Q.DIFFICULTIES)
        appr = f4.multiselect("Approach", Q.APPROACHES)
        g1, g2, g3 = st.columns(3)
        qtypes = g1.multiselect("Question type", ["single", "multi"])
        src = g2.selectbox("Source", ["All", "original", "imported"])
        include_drafts = g3.toggle("Include draft (unreviewed) questions", value=True,
                                   help="Draft questions have not been reviewed by a PMP-certified reviewer yet.")
        if include_drafts:
            st.caption("⚠️ Draft questions are included. They may contain errors until reviewed.")
        if st.button("Start practice", type="primary", icon=":material/play_arrow:"):
            statuses = Q.practice_pool_statuses(include_drafts)
            seen = {"Review incorrect": "incorrect", "Bookmarked": "bookmarked", "Unseen": "unseen"}.get(mode, "all")
            if mode == "Adaptive":
                qs = Q.adaptive_set(user.id, n, include_drafts)
            else:
                t_filter = tasks
                if mode == "Weak topics":
                    t_filter = [w["task"] for w in Q.weak_tasks(user.id, min_attempts=1, top=5)] or tasks
                qs = Q.filter_questions(user.id, domains=doms or None, tasks=t_filter or None, difficulty=diff or None,
                                        approach=appr or None, qtypes=qtypes or None,
                                        source_type=None if src == "All" else src, statuses=statuses, seen=seen,
                                        limit=n, shuffle=True)
            if not qs:
                st.warning("No questions match these filters.")
            else:
                S["qb"] = {"ids": [q["id"] for q in qs], "qs": {q["id"]: q for q in qs}, "i": 0, "done": {},
                           "t0": time.time(), "qstart": time.time(), "timed": timing.startswith("Timed"),
                           "limit": 76 * len(qs)}
                st.rerun()
    st.stop()

qb = S["qb"]
ids = qb["ids"]
i = qb["i"]
q = qb["qs"][ids[i]]

top1, top2, top3 = st.columns([3, 1, 1])
answered = len(qb["done"])
top1.progress(answered / len(ids), text=f"Question {i + 1} of {len(ids)} · {answered} answered")
if qb["timed"]:
    left = int(qb["limit"] - (time.time() - qb["t0"]))
    top2.metric("Time left", f"{max(left, 0) // 60}:{max(left, 0) % 60:02d}")
    if left <= 0:
        st.error("Time is up for this timed set. You can still review your answers.")
if top3.button("End session", icon=":material/stop:"):
    S.pop("qb")
    st.rerun()

with st.expander("Question navigator"):
    nav_cols = st.columns(10)
    for k, qid in enumerate(ids):
        d = qb["done"].get(qid)
        label = f"{'✅' if d and d['ok'] else '❌' if d else '⬜'} {k + 1}"
        if nav_cols[k % 10].button(label, key=f"nav{k}"):
            qb["i"] = k
            qb["qstart"] = time.time()
            st.rerun()

with st.container(border=True):
    st.markdown(pill(q["task_code"], "blue") + pill(tidx.get(q["task_code"], {}).get("title", ""), "grey") +
                pill(q["approach"], "teal") + pill(q["difficulty"], "gold") +
                pill(q["review_status"], "red" if q["review_status"] == "draft" else "teal") +
                pill(q["source_type"], "violet"), unsafe_allow_html=True)
    if q.get("scenario"):
        st.markdown(f"_{esc(q['scenario'])}_")
    st.markdown(f'<div class="pm-q"><b>{esc(q["stem"])}</b></div>', unsafe_allow_html=True)
    keys = [o["key"] for o in q["options"]]
    txt = {o["key"]: o["text"] for o in q["options"]}
    done = qb["done"].get(q["id"])

    if not done:
        if q["qtype"] == "multi":
            st.caption(f"Select {len(q['correct'])}.")
            sel = [k for k in keys if st.checkbox(f"{k}. {txt[k]}", key=f"q{q['id']}_{k}")]
        else:
            choice = st.radio("Answer", keys, format_func=lambda k: f"{k}. {txt[k]}", index=None, key=f"q{q['id']}",
                              label_visibility="collapsed")
            sel = [choice] if choice else []
        conf = st.select_slider("Confidence", ["low", "medium", "high"], value="medium", key=f"c{q['id']}")
        if st.button("Submit answer", type="primary", disabled=not sel):
            secs = time.time() - qb["qstart"]
            ok = Q.record_attempt(user.id, q["id"], sel, secs, conf)
            qb["done"][q["id"]] = {"ok": ok, "sel": sel, "secs": round(secs)}
            st.rerun()
    else:
        for k in keys:
            cls = "correct" if k in q["correct"] else "wrong" if k in done["sel"] else ""
            mark = "✔" if k in q["correct"] else "✘" if k in done["sel"] else ""
            why = "" if k in q["correct"] else f"<br><span class='pm-muted'>{esc(q['option_explanations'].get(k, ''))}</span>"
            st.markdown(f'<div class="pm-option {cls}"><b>{k}.</b> {esc(txt[k])} {mark}{why}</div>', unsafe_allow_html=True)
        (st.success if done["ok"] else st.error)(
            ("Correct. " if done["ok"] else f"Incorrect - the answer is {', '.join(q['correct'])}. ") +
            f"Solved in {done['secs']} s (estimate {q['est_seconds']} s).")
        st.markdown(f"**Why the correct answer is best:** {q['explanation']}")
        st.caption(f"{q['qid']} · {q['source_attribution']} · created {q['created_at']:%d %b %Y}")

c1, c2, c3, c4 = st.columns(4)
if c1.button("◀ Previous", disabled=i == 0, width="stretch"):
    qb["i"] -= 1
    qb["qstart"] = time.time()
    st.rerun()
if c2.button("Next ▶", disabled=i == len(ids) - 1, width="stretch"):
    qb["i"] += 1
    qb["qstart"] = time.time()
    st.rerun()
bm = Q.filter_questions(user.id, seen="bookmarked")
is_bm = any(b["id"] == q["id"] for b in bm)
if c3.button("★ Bookmarked" if is_bm else "☆ Bookmark", width="stretch"):
    Q.toggle_bookmark(user.id, q["id"])
    st.rerun()
with c4.popover("⚑ Flag as ambiguous", width="stretch"):
    reason = st.text_area("What is unclear or wrong?", key=f"fl{q['id']}")
    if st.button("Send flag", key=f"fls{q['id']}", disabled=not reason):
        Q.flag_question(user.id, q["id"], reason)
        st.success("Thanks - a reviewer will check it.")

if answered == len(ids):
    ok = sum(1 for d in qb["done"].values() if d["ok"])
    st.success(f"Session complete: {ok}/{len(ids)} correct ({round(100 * ok / len(ids))}%). Wrong answers are saved in your Mistake Notebook.")
    if st.button("New practice set", type="primary"):
        S.pop("qb")
        st.rerun()
note("All questions are original practice items. They are not real PMI exam questions and no recalled or leaked content is used.")
