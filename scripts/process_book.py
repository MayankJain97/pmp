"""Register and process a PDF book you own, page by page, from the command line.

Usage:
  python scripts/process_book.py <path-to-pdf> --title "..." --author "..." --edition "..." --publisher "..." \
      --actor <admin-username> --i-own-this-book

Prints an honest progress report (processed / errors / OCR-required pages).
"""
import argparse
import json
from pathlib import Path

import _bootstrap  # noqa: F401
from sqlalchemy import select

from pmp.db import init_db, session_scope
from pmp.models import User
from pmp.services import books
from pmp.services.auth import _cu
from pmp.services.content import seed_all

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--title", required=True)
    ap.add_argument("--author", default="")
    ap.add_argument("--edition", default="")
    ap.add_argument("--publisher", default="")
    ap.add_argument("--actor", required=True, help="username of an admin/instructor")
    ap.add_argument("--i-own-this-book", action="store_true")
    a = ap.parse_args()
    init_db()
    seed_all()
    with session_scope() as s:
        u = s.scalar(select(User).where(User.username == a.actor))
        if not u:
            raise SystemExit("Actor not found")
        actor = _cu(u)
    path = Path(a.pdf)
    bid = books.register_book(actor, path, a.title, a.author, a.edition, a.publisher, a.i_own_this_book)
    print(json.dumps(books.process_book(actor, bid, path), indent=1))
