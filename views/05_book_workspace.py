import hashlib

import pandas as pd
import plotly.express as px
import streamlit as st

from pmp.config import PRIVATE_DIR
from pmp.rbac import has_perm
from pmp.services import books
from pmp.services.content import task_index
from pmp.ui.session import guard, safe
from pmp.ui.theme import BLUE, GOLD, RED, TEAL, esc, hero, kpi_row, note, plotly_layout

user = guard("learn.view", "book_workspace")
hero("Book Workspace", "Read your own PMP books page by page, with honest progress tracking and ECO mapping")
can_manage = has_perm(user.role, "books.manage")

note("Only use books you own or are licensed to use. The portal never bypasses passwords or DRM. Extracted page text stays "
     "in data/private on this server for your own study; notes and questions are original and cite page ranges.")

if can_manage:
    with st.expander("Add a book", expanded=not books.books()):
        up = st.file_uploader("PDF file", type=["pdf"])
        c1, c2 = st.columns(2)
        title = c1.text_input("Title")
        author = c2.text_input("Author / organisation")
        c3, c4 = st.columns(2)
        edition = c3.text_input("Edition")
        publisher = c4.text_input("Publisher")
        attest = st.checkbox("I confirm I own this copy or am licensed to use it for personal study.")
        if st.button("Register book", type="primary", disabled=not (up and title and attest)):
            raw = up.getvalue()
            dest = PRIVATE_DIR / "uploads" / f"{hashlib.sha256(raw).hexdigest()[:16]}.pdf"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
            bid = safe(books.register_book, user, dest, title, author, edition, publisher, attest)
            if bid:
                st.session_state[f"book_path_{bid}"] = str(dest)
                st.success("Book registered. Now process its pages below.")
                st.rerun()

bl = books.books()
if not bl:
    st.info("No books registered yet." + (" Add one above, or run `python scripts/process_book.py`." if can_manage else ""))
    st.stop()

book = st.selectbox("Book", bl, format_func=lambda b: f"{b['title']} ({b['edition']})" if b["edition"] else b["title"])
pr = books.progress(book["id"])

kpi_row([
    ("Total pages", pr["total_pages"], esc(book["file"]), BLUE),
    ("Processed", pr["processed"], f"{pr['coverage_pct']}% coverage", TEAL),
    ("Pending", pr["pending"], "not yet processed", GOLD),
    ("Errors / OCR needed", f"{pr['errors']} / {pr['ocr_required']}", "flagged pages", RED),
    ("Chapter notes", pr["notes"], f"{pr['questions']} book-linked questions", BLUE),
])
st.write("")
if pr["fully_read"]:
    st.success("Every page has a usable text layer or was classified as blank. No extraction errors.")
else:
    st.warning("Not every page has been processed successfully yet - this book is not marked as fully read.")
st.caption(f"Pages with figures/tables detected: {pr['pages_with_figures_or_tables']} · with formulas: {pr['pages_with_formulas']} · "
           f"blank: {pr['blank_pages']}. 'Processed' means text was extracted and classified; it does not mean notes exist for that page.")

tab_ch, tab_pages, tab_toc = st.tabs(["Chapters & notes", "Page tracker", "Table of contents"])
tidx = task_index()

with tab_ch:
    chs = books.chapters(book["id"])
    notes = books.chapter_notes(book["id"])
    st.dataframe(pd.DataFrame([{"Chapter / section": c["title"], "PDF pages": f"{c['start']}-{c['end']}",
                                "ECO tasks (auto-mapped)": ", ".join(c["eco"]),
                                "Notes": notes.get(c["key"], {}).get("status", "none")} for c in chs]),
                 hide_index=True, width="stretch")
    ch = st.selectbox("Open chapter", chs, format_func=lambda c: f"{c['title']} (pp. {c['start']}-{c['end']})")
    existing = notes.get(ch["key"])
    if existing:
        st.markdown(f"**Status:** {existing['status']} · ECO: {', '.join(existing['eco'])} · updated {existing['updated']:%d %b %Y}")
        st.markdown(existing["content"])
    else:
        st.info("No notes for this chapter yet.")
    if has_perm(user.role, "content.edit"):
        with st.expander("Write or edit original chapter notes"):
            with st.form(f"note_{ch['key']}"):
                content = st.text_area("Notes (Markdown). Use your own words; cite page ranges.",
                                       existing["content"] if existing else
                                       "### Overview\n\n### Key concepts\n\n### Terminology\n\n### Examples\n\n### Exam relevance\n\n"
                                       "### Common mistakes & traps\n\n### Takeaways\n\n### Revision summary\n", height=320)
                eco = st.multiselect("ECO tasks", list(tidx), default=existing["eco"] if existing else ch["eco"])
                status = st.selectbox("Status", ["draft", "reviewed", "published"])
                if st.form_submit_button("Save notes", type="primary"):
                    safe(books.save_chapter_note, user, book["id"], ch["key"], ch["title"], content, eco, status)
                    st.rerun()
        if books.ai_available():
            if st.button("Draft notes + 10 questions with AI (saved as draft)", icon=":material/auto_awesome:"):
                with st.spinner("Drafting original notes from this chapter..."):
                    res = safe(books.ai_draft_chapter, user, book["id"], ch)
                if res:
                    st.success(f"Drafted notes and {res['questions']} draft questions. Missing pages: {res['missing_pages'] or 'none'}")
        else:
            st.caption("AI drafting is off. Set ANTHROPIC_API_KEY in secrets to enable it.")
    if can_manage:
        with st.expander("Read alongside (private extracted text, owner only)"):
            pg = st.number_input("PDF page", ch["start"], ch["end"], ch["start"])
            txt = books.page_text_private(book["id"], int(pg))
            st.text_area("Extracted text", txt or "Not processed yet.", height=300, disabled=True)

with tab_pages:
    pdf = pd.DataFrame(books.pages(book["id"]))
    fig = px.histogram(pdf, x="page", color="status", nbins=min(80, len(pdf)),
                       color_discrete_map={"processed": TEAL, "pending": GOLD, "error": RED, "ocr_required": "#7856D8"})
    st.plotly_chart(plotly_layout(fig, 220), width="stretch")
    flt = st.multiselect("Status filter", ["processed", "pending", "error", "ocr_required"], default=[])
    st.dataframe(pdf[pdf["status"].isin(flt)] if flt else pdf, hide_index=True, width="stretch", height=420)
    if can_manage:
        path = st.session_state.get(f"book_path_{book['id']}")
        c1, c2, c3 = st.columns(3)
        start = c1.number_input("From page", 1, book["pages"], 1)
        end = c2.number_input("To page", 1, book["pages"], book["pages"])
        manual = c3.text_input("PDF path on server", path or "", help="Path used to (re)process the file")
        if st.button("Process pages", type="primary", disabled=not manual):
            from pathlib import Path

            with st.spinner("Processing pages..."):
                res = safe(books.process_book, user, book["id"], Path(manual), int(start), int(end))
            if res:
                st.success(f"Processed. Coverage now {res['coverage_pct']}%.")
                st.rerun()

with tab_toc:
    for e in book["toc"]:
        if e["depth"] <= 3:
            st.markdown(f"{'&nbsp;' * 6 * e['depth']}{esc(e['title'])} <span class='pm-muted'>p.{e['page']}</span>",
                        unsafe_allow_html=True)
