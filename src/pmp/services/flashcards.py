"""Flashcards with SM-2 spaced repetition (Wozniak, SuperMemo 2, 1987).

Quality q in 0..5. If q < 3 the card restarts (repetitions=0, interval=1).
EF' = EF + (0.1 - (5-q)*(0.08 + (5-q)*0.02)), floored at 1.3.
Intervals: 1 day, 6 days, then previous interval * EF.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, or_, select

from ..db import session_scope
from ..models import Flashcard, FlashcardReview
from .audit import track


def sm2(quality: int, easiness: float, interval: int, repetitions: int) -> tuple[float, int, int]:
    if not 0 <= quality <= 5:
        raise ValueError("quality must be 0..5")
    if quality < 3:
        repetitions, interval = 0, 1
    else:
        repetitions += 1
        interval = 1 if repetitions == 1 else 6 if repetitions == 2 else round(interval * easiness)
    easiness = max(1.3, easiness + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)))
    return round(easiness, 3), interval, repetitions


def _latest_states(s, user_id: int) -> dict[int, FlashcardReview]:
    sub = (select(FlashcardReview.card_id, func.max(FlashcardReview.id).label("mid"))
           .where(FlashcardReview.user_id == user_id).group_by(FlashcardReview.card_id).subquery())
    rows = s.scalars(select(FlashcardReview).join(sub, FlashcardReview.id == sub.c.mid)).all()
    return {r.card_id: r for r in rows}


def _visible(user_id: int):
    return or_(Flashcard.owner_id.is_(None), Flashcard.owner_id == user_id)


def classify(state: FlashcardReview | None) -> str:
    if state is None:
        return "new"
    if state.repetitions == 0:
        return "learning"
    if state.easiness < 1.8:
        return "difficult"
    if state.interval_days >= 21:
        return "mastered"
    return "review"


def stats(user_id: int) -> dict:
    with session_scope() as s:
        cards = s.scalars(select(Flashcard.id).where(_visible(user_id))).all()
        st = _latest_states(s, user_id)
    out = {"new": 0, "learning": 0, "review": 0, "difficult": 0, "mastered": 0, "due_today": 0, "total": len(cards)}
    today = date.today()
    for cid in cards:
        stt = st.get(cid)
        out[classify(stt)] += 1
        if stt is None or stt.due <= today:
            out["due_today"] += 1
    return out


def due_cards(user_id: int, deck: str | None = None, limit: int = 20, new_limit: int = 10) -> list[dict]:
    today = date.today()
    with session_scope() as s:
        stmt = select(Flashcard).where(_visible(user_id))
        if deck:
            stmt = stmt.where(Flashcard.deck == deck)
        cards = s.scalars(stmt).all()
        st = _latest_states(s, user_id)
        due, new = [], []
        for c in cards:
            stt = st.get(c.id)
            d = {"id": c.id, "front": c.front, "back": c.back, "deck": c.deck, "task_code": c.task_code,
                 "source": c.source, "state": classify(stt)}
            if stt is None:
                new.append(d)
            elif stt.due <= today:
                due.append(d)
    return (due + new[:new_limit])[:limit]


def review(user_id: int, card_id: int, quality: int) -> dict:
    with session_scope() as s:
        card = s.get(Flashcard, card_id)
        if not card or (card.owner_id not in (None, user_id)):
            raise PermissionError("Card not available")
        prev = _latest_states(s, user_id).get(card_id)
        ef, iv, reps = (prev.easiness, prev.interval_days, prev.repetitions) if prev else (2.5, 0, 0)
        ef, iv, reps = sm2(quality, ef, iv, reps)
        due = date.today() + timedelta(days=iv)
        s.add(FlashcardReview(user_id=user_id, card_id=card_id, quality=quality, easiness=ef,
                              interval_days=iv, repetitions=reps, due=due))
        track(s, user_id, "flashcard_review", "flashcards", card_id=card_id, quality=quality)
        return {"easiness": ef, "interval": iv, "due": due}


def decks(user_id: int) -> list[str]:
    with session_scope() as s:
        return sorted(set(s.scalars(select(Flashcard.deck).where(_visible(user_id)))))


def add_card(user_id: int, front: str, back: str, deck: str = "My cards", task_code: str = "", source: str = "personal") -> None:
    with session_scope() as s:
        s.add(Flashcard(owner_id=user_id, front=front, back=back, deck=deck, task_code=task_code, source=source))
