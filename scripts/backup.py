"""Export every table to a timestamped JSON file (portable between SQLite and PostgreSQL).

Usage: python scripts/backup.py [output_dir]   (default: backups/)
Backups contain personal data and password hashes: store them securely and never commit them.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import _bootstrap  # noqa: F401
from sqlalchemy import select

from pmp.db import Base, get_engine, init_db

if __name__ == "__main__":
    init_db()
    out = Path(sys.argv[1] if len(sys.argv) > 1 else _bootstrap.ROOT / "backups")
    out.mkdir(parents=True, exist_ok=True)
    data = {}
    with get_engine().connect() as c:
        for t in Base.metadata.sorted_tables:
            data[t.name] = [dict(r._mapping) for r in c.execute(select(t))]
    f = out / f"pmp_backup_{datetime.now():%Y%m%d_%H%M%S}.json"
    f.write_text(json.dumps(data, default=str), encoding="utf-8")
    print(f"Wrote {f} ({sum(len(v) for v in data.values())} rows across {len(data)} tables)")
