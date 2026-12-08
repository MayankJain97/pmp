import streamlit as st

from pmp.services import flashcards as F
from pmp.services.content import task_index
from pmp.ui.session import guard
from pmp.ui.theme import esc, hero, kpi_row, pill

user = guard("flashcards.own", "flashcards")
hero("Flashcards", "Spaced repetition with the SM-2 algorithm")
S = st.session_state

stt = F.stats(user.id)
kpi_row([
    ("Due today", stt["due_today"], f"of {stt['total']} cards", "#3157D5"),
    ("New", stt["new"], "", "#F2B84B"),
    ("Learning", stt["learning"], "", "#7856D8"),
    ("Review", stt["review"], "", "#12A89D"),
    ("Difficult / mastered", f"{stt['difficult']} / {stt['mastered']}", "mastered = interval ≥ 21 days", "#10213A"),
])
st.write("")

c1, c2 = st.columns([1, 2.2])
with c1:
    deck = st.selectbox("Deck", ["All decks"] + F.decks(user.id))
    target = st.slider("Daily target", 5, 60, 20)
    st.caption("SM-2: rate your recall 0-5. Ratings below 3 reset the card; higher ratings grow the interval (1, 6, then x ease).")
    with st.expander("Add your own card"):
        with st.form("addcard", clear_on_submit=True):
            fr = st.text_area("Front")
            bk = st.text_area("Back")
            tc = st.selectbox("ECO task (optional)", [""] + list(task_index()))
            if st.form_submit_button("Add card") and fr and bk:
                F.add_card(user.id, fr, bk, "My cards", tc)
                st.success("Added.")
with c2:
    cards = F.due_cards(user.id, None if deck == "All decks" else deck, limit=target)
    if not cards:
        st.success("Nothing due. Come back tomorrow, or pick another deck.")
        st.stop()
    idx = S.get("fc_i", 0) % len(cards)
    card = cards[idx]
    st.markdown(pill(card["deck"], "violet") + pill(card["state"], "grey") + (pill(card["task_code"], "blue") if card["task_code"] else ""),
                unsafe_allow_html=True)
    st.markdown(f'<div class="pm-card" style="min-height:140px;font-size:1.25rem;display:flex;align-items:center;'
                f'justify-content:center;text-align:center"><b>{esc(card["front"])}</b></div>', unsafe_allow_html=True)
    if S.get("fc_show") != card["id"]:
        if st.button("Show answer", type="primary", width="stretch"):
            S["fc_show"] = card["id"]
            st.rerun()
    else:
        st.markdown(f'<div class="pm-card" style="background:#F2F6FF">{esc(card["back"]).replace(chr(10), "<br>")}</div>',
                    unsafe_allow_html=True)
        labels = {0: "Blackout", 1: "Wrong", 2: "Hard wrong", 3: "Hard", 4: "Good", 5: "Easy"}
        cols = st.columns(6)
        for qv, lab in labels.items():
            if cols[qv].button(f"{qv} · {lab}", key=f"r{qv}", width="stretch"):
                res = F.review(user.id, card["id"], qv)
                S["fc_show"] = None
                S["fc_i"] = idx + (0 if qv < 3 else 0)
                st.toast(f"Next review in {res['interval']} day(s)")
                st.rerun()
    st.caption(f"Card {idx + 1} of {len(cards)} in this session · source: {card['source']}")
