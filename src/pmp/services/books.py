"""Book Reading Workspace: page-by-page processing with honest progress tracking.

Copyright: extracted page text is stored only under data/private/ (gitignored) on the
machine that processed the book, for the authorised owner's own study. The database keeps
statistics, section mapping and ORIGINAL notes/questions - never the book text itself.
"""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from pathlib import Path

from sqlalchemy import func, select

from ..config import PRIVATE_DIR, get_settings
from ..db import session_scope
from ..models import Book, BookPage, Note, Question, utcnow
from ..rbac import require
from .audit import audit, track
from .content import question_from_dict

MIN_TEXT_CHARS = 40
FORMULA_RE = re.compile(r"\b(EV|PV|AC|CPI|SPI|EAC|ETC|VAC|TCPI|BAC)\b\s*[=/x×]|\(\s*O\s*\+\s*4M|n\s*\(\s*n\s*[-−]\s*1\s*\)")
FIGURE_RE = re.compile(r"\b(Figure|Table)\s+\d+[-–.]\d+")

# Section-title keywords -> ECO 2026 task codes (heuristic; reviewers can correct per page)
ECO_KEYWORDS = {
    "governance": ["D3.T1"], "compliance": ["D3.T2"], "change": ["D3.T3"], "issue": ["D3.T4"],
    "risk": ["D3.T5"], "improvement": ["D3.T6"], "lessons": ["D3.T6"], "organizational change": ["D3.T7"],
    "environment": ["D3.T8"], "scope": ["D2.T2"], "value": ["D2.T3"], "benefit": ["D2.T3"],
    "resources": ["D2.T4", "D1.T3"], "procurement": ["D2.T5"], "contract": ["D2.T5"], "finance": ["D2.T6"],
    "cost": ["D2.T6"], "quality": ["D2.T7"], "schedule": ["D2.T8"], "tailoring": ["D2.T1"],
    "development approach": ["D2.T1"], "life cycle": ["D2.T1"], "phases": ["D2.T10"], "stakeholder": ["D1.T4", "D1.T5", "D1.T6"],
    "leader": ["D1.T3"], "culture": ["D1.T3", "D3.T7"], "team": ["D1.T3"], "communication": ["D1.T8"],
    "sustainability": ["D2.T7", "D3.T2"], "artificial intelligence": ["D3.T8"], "inputs and outputs": ["D2.T9"],
    "tools and techniques": ["D2.T9"], "pmo": ["D3.T1"], "principles": ["D1.T1"], "holistic": ["D1.T1"],
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _outline(reader) -> list[dict]:
    out = []

    def walk(items, depth):
        for it in items:
            if isinstance(it, list):
                walk(it, depth + 1)
                continue
            try:
                pg = reader.get_destination_page_number(it) + 1
            except Exception:
                pg = None
            out.append({"depth": depth, "title": str(it.title).strip(), "page": pg})

    try:
        walk(reader.outline, 0)
    except Exception:
        pass
    return out


def map_tasks(title: str) -> list[str]:
    t = title.lower()
    codes: list[str] = []
    for kw, cs in ECO_KEYWORDS.items():
        if kw in t:
            codes += [c for c in cs if c not in codes]
    return codes


def section_for_page(toc: list[dict], page: int) -> dict | None:
    best = None
    for e in toc:
        if e["page"] and e["page"] <= page and e["depth"] >= 1:
            if best is None or e["page"] > best["page"] or (e["page"] == best["page"] and e["depth"] > best["depth"]):
                best = e
    return best


def register_book(actor, path: Path, title: str, author: str, edition: str, publisher: str,
                  owner_attested: bool) -> int:
    require(actor.as_dict(), "books.manage")
    if not owner_attested:
        raise PermissionError("Confirm you own or are licensed to use this book for personal study.")
    import pypdf

    digest = sha256(path)
    reader = pypdf.PdfReader(str(path))
    if reader.is_encrypted:
        # Only open with an empty user password (no restrictions bypassed). Refuse otherwise.
        if not reader.decrypt(""):
            raise PermissionError("This PDF is password-protected. Open it with your own password outside the portal.")
    toc = _outline(reader)
    with session_scope() as s:
        existing = s.scalar(select(Book).where(Book.file_sha256 == digest))
        if existing:
            return existing.id
        b = Book(title=title, author=author, edition=edition, publisher=publisher, file_name=path.name,
                 file_sha256=digest, total_pages=len(reader.pages), toc=toc, owner_attested=True,
                 uploaded_by=actor.id)
        s.add(b)
        s.flush()
        for p in range(1, len(reader.pages) + 1):
            s.add(BookPage(book_id=b.id, page_no=p))
        audit(s, actor.id, "book.register", f"book:{b.id}", file=path.name, pages=len(reader.pages))
        return b.id


def process_book(actor, book_id: int, path: Path, start: int = 1, end: int | None = None) -> dict:
    """Extract and classify every page in [start, end]. Each page gets an explicit status."""
    require(actor.as_dict(), "books.manage")
    import pypdf

    reader = pypdf.PdfReader(str(path))
    if reader.is_encrypted and not reader.decrypt(""):
        raise PermissionError("Password-protected PDF; not processed.")
    outdir = PRIVATE_DIR / "books" / str(book_id)
    outdir.mkdir(parents=True, exist_ok=True)
    with session_scope() as s:
        book = s.get(Book, book_id)
        toc = book.toc
        end = min(end or book.total_pages, book.total_pages)
        pages = {p.page_no: p for p in s.scalars(select(BookPage).where(BookPage.book_id == book_id,
                                                                         BookPage.page_no.between(start, end)))}
        for n in range(start, end + 1):
            rec = pages[n]
            try:
                page = reader.pages[n - 1]
                text = (page.extract_text() or "").replace("\x00", "")  # Postgres rejects NUL
                has_images = False
                try:
                    has_images = len(page.images) > 0
                except Exception:
                    pass
                rec.char_count = len(text.strip())
                rec.has_formula = bool(FORMULA_RE.search(text))
                rec.has_figure = bool(FIGURE_RE.search(text)) or has_images
                sec = section_for_page(toc, n)
                rec.section = sec["title"] if sec else ""
                rec.task_codes = map_tasks(rec.section)
                if rec.char_count >= MIN_TEXT_CHARS:
                    rec.status = "processed"
                    (outdir / f"page_{n:04d}.txt").write_text(text, encoding="utf-8")
                elif has_images:
                    rec.status = "ocr_required"
                    rec.error = "No usable text layer; page appears to be an image. OCR or manual review needed."
                else:
                    rec.status = "processed"  # genuinely blank / separator page
                    rec.error = "Blank or near-blank page"
            except Exception as e:  # keep going, but record the failure
                rec.status = "error"
                rec.error = f"{type(e).__name__}: {e}"[:500]
        audit(s, actor.id, "book.process", f"book:{book_id}", start=start, end=end)
    return progress(book_id)


def progress(book_id: int) -> dict:
    with session_scope() as s:
        b = s.get(Book, book_id)
        rows = dict(s.execute(select(BookPage.status, func.count(BookPage.id))
                              .where(BookPage.book_id == book_id).group_by(BookPage.status)).all())
        figs = s.scalar(select(func.count(BookPage.id)).where(BookPage.book_id == book_id, BookPage.has_figure.is_(True))) or 0
        forms = s.scalar(select(func.count(BookPage.id)).where(BookPage.book_id == book_id, BookPage.has_formula.is_(True))) or 0
        blank = s.scalar(select(func.count(BookPage.id)).where(BookPage.book_id == book_id, BookPage.error == "Blank or near-blank page")) or 0
        notes = s.scalar(select(func.count(Note.id)).where(Note.scope == "book_chapter", Note.ref.like(f"book:{book_id}:%"))) or 0
        qs = s.scalar(select(func.count(Question.id)).where(Question.book_ref["book_id"].as_integer() == book_id)) or 0
    total = b.total_pages
    done = rows.get("processed", 0)
    return {"book_id": book_id, "title": b.title, "total_pages": total, "processed": done,
            "pending": rows.get("pending", 0), "errors": rows.get("error", 0), "ocr_required": rows.get("ocr_required", 0),
            "blank_pages": blank, "pages_with_figures_or_tables": figs, "pages_with_formulas": forms,
            "notes": notes, "questions": qs,
            "coverage_pct": round(100 * done / total, 1) if total else 0,
            "fully_read": done == total and rows.get("error", 0) == 0 and rows.get("ocr_required", 0) == 0}


def books() -> list[dict]:
    with session_scope() as s:
        return [{"id": b.id, "title": b.title, "author": b.author, "edition": b.edition, "publisher": b.publisher,
                 "file": b.file_name, "pages": b.total_pages, "toc": b.toc} for b in s.scalars(select(Book))]


def pages(book_id: int) -> list[dict]:
    with session_scope() as s:
        return [{"page": p.page_no, "status": p.status, "chars": p.char_count, "figure": p.has_figure,
                 "formula": p.has_formula, "section": p.section, "eco": ", ".join(p.task_codes), "error": p.error}
                for p in s.scalars(select(BookPage).where(BookPage.book_id == book_id).order_by(BookPage.page_no))]


def chapters(book_id: int) -> list[dict]:
    """Top-level (depth 2) sections with page ranges, used as 'chapters' for notes."""
    with session_scope() as s:
        b = s.get(Book, book_id)
        toc = [e for e in b.toc if e["page"]]
        total = b.total_pages
    secs = [e for e in toc if e["depth"] == 2]
    out = []
    for i, e in enumerate(secs):
        nxt = next((x["page"] for x in toc if x["page"] > e["page"] and x["depth"] <= 2), total + 1)
        out.append({"key": re.sub(r"[^a-z0-9]+", "-", e["title"].lower()).strip("-")[:60], "title": e["title"],
                    "start": e["page"], "end": max(e["page"], nxt - 1), "eco": map_tasks(e["title"])})
    return out


def page_text_private(book_id: int, page_no: int) -> str | None:
    """Owner-only local access to extracted text for reading alongside notes. Never published."""
    f = PRIVATE_DIR / "books" / str(book_id) / f"page_{page_no:04d}.txt"
    return f.read_text(encoding="utf-8") if f.exists() else None


def save_chapter_note(actor, book_id: int, chapter_key: str, title: str, content: str, task_codes: list[str],
                      status: str = "draft") -> int:
    require(actor.as_dict(), "content.edit")
    ref = f"book:{book_id}:{chapter_key}"
    with session_scope() as s:
        n = s.scalar(select(Note).where(Note.scope == "book_chapter", Note.ref == ref))
        if not n:
            n = Note(scope="book_chapter", ref=ref)
            s.add(n)
        n.title, n.content, n.task_codes, n.status, n.updated_at = title, content, task_codes, status, utcnow()
        s.flush()
        audit(s, actor.id, "book.note_saved", ref)
        return n.id


def chapter_notes(book_id: int) -> dict[str, dict]:
    with session_scope() as s:
        return {n.ref.split(":", 2)[2]: {"id": n.id, "title": n.title, "content": n.content, "eco": n.task_codes,
                                         "status": n.status, "updated": n.updated_at}
                for n in s.scalars(select(Note).where(Note.scope == "book_chapter", Note.ref.like(f"book:{book_id}:%")))}


# ---------------------------------------------------------------- optional AI drafting
AI_SYSTEM = (
    "You are a PMP instructor writing ORIGINAL study material. You will receive excerpts from a book the "
    "user owns. Never copy sentences, tables or lists from the excerpt; explain concepts in your own words. "
    "Keep any quotation under 15 words. Map content to the PMI ECO 2026 task codes provided."
)


def ai_available() -> bool:
    return bool(get_settings().anthropic_api_key)


def ai_draft_chapter(actor, book_id: int, chapter: dict, max_chars: int = 60000) -> dict:
    """Draft original chapter notes + up to 10 draft questions using the Anthropic API (if configured).
    Output is saved as DRAFT for human review."""
    require(actor.as_dict(), "content.edit")
    cfg = get_settings()
    if not cfg.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured.")
    parts, missing = [], []
    for p in range(chapter["start"], chapter["end"] + 1):
        t = page_text_private(book_id, p)
        if t is None:
            missing.append(p)
        else:
            parts.append(f"[page {p}]\n{t}")
    excerpt = "\n\n".join(parts)[:max_chars]
    prompt = (
        f"Chapter: {chapter['title']} (PDF pages {chapter['start']}-{chapter['end']}). Candidate ECO tasks: {chapter['eco']}.\n"
        "Return JSON with keys: notes_markdown (overview, concepts in plain English, terminology, examples, "
        "comparison table, exam relevance, common mistakes, exam traps, takeaways, revision summary), "
        "eco_tasks (list), questions (list of up to 10 objects with qid, stem, options {A..D}, correct [..], "
        "explanation, why_wrong {..}, task_code, topic, difficulty, approach, category, page_range).\n\n"
        f"EXCERPT:\n{excerpt}"
    )
    body = json.dumps({"model": cfg.anthropic_model, "max_tokens": 8000, "system": AI_SYSTEM,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, method="POST", headers={
        "x-api-key": cfg.anthropic_api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        resp = json.loads(r.read())
    text = "".join(c.get("text", "") for c in resp.get("content", []))
    m = re.search(r"\{.*\}", text, re.S)
    data = json.loads(m.group(0)) if m else {"notes_markdown": text, "questions": [], "eco_tasks": chapter["eco"]}
    save_chapter_note(actor, book_id, chapter["key"], chapter["title"], data.get("notes_markdown", ""),
                      data.get("eco_tasks", chapter["eco"]))
    n_q = 0
    with session_scope() as s:
        for i, q in enumerate(data.get("questions", []), 1):
            q["qid"] = f"Q-BK{book_id}-{chapter['key'][:12]}-{i:02d}"
            if s.scalar(select(Question).where(Question.qid == q["qid"])):
                continue
            q["book_ref"] = {"book_id": book_id, "chapter": chapter["title"], "pages": q.get("page_range", "")}
            s.add(question_from_dict(q, "original", f"AI draft from user's book (book {book_id})", "draft"))
            n_q += 1
        track(s, actor.id, "ai_draft", "book_workspace", chapter=chapter["title"], questions=n_q)
    return {"questions": n_q, "missing_pages": missing}
