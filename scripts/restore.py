"""Restore a JSON backup created by backup.py into an EMPTY database.

Usage: python scripts/restore.py <backup.json> [--force]
--force deletes existing rows first (destructive; take a backup before using it).
"""
import json
import sys
from datetime import date, datetime

import _bootstrap  # noqa: F401
from sqlalchemy import Date, DateTime, delete, func, select

from pmp.db import Base, get_engine, init_db


def _coerce(table, row):
    out = {}
    for k, v in row.items():
        col = table.c.get(k)
        if col is None:
            continue
        if v is not None and isinstance(col.type, DateTime):
            v = datetime.fromisoformat(v)
        elif v is not None and isinstance(col.type, Date):
            v = date.fromisoformat(v)
        out[k] = v
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    force = "--force" in sys.argv
    data = json.loads(open(sys.argv[1], encoding="utf-8").read())
    init_db()
    eng = get_engine()
    with eng.begin() as c:
        has_rows = any(c.execute(select(func.count()).select_from(t)).scalar() for t in Base.metadata.sorted_tables)
        if has_rows and not force:
            raise SystemExit("Database is not empty. Re-run with --force to replace its contents.")
        for t in reversed(Base.metadata.sorted_tables):
            c.execute(delete(t))
        for t in Base.metadata.sorted_tables:
            rows = [_coerce(t, r) for r in data.get(t.name, [])]
            if rows:
                c.execute(t.insert(), rows)
        if eng.dialect.name == "postgresql":  # move id sequences past restored ids
            from sqlalchemy import text

            for t in Base.metadata.sorted_tables:
                if "id" in t.c:
                    c.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), "
                                   f"COALESCE((SELECT MAX(id) FROM {t.name}), 0) + 1, false)"))
    print("Restore complete.")
