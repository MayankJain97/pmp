"""Create tables and load shipped content. Safe to run repeatedly.

Usage: python scripts/init_db.py
"""
import _bootstrap  # noqa: F401

from pmp.db import init_db
from pmp.services.content import seed_all

if __name__ == "__main__":
    init_db()
    print("Seeded:", seed_all())
