"""Create a Super Admin from the command line (no default credentials exist).

Usage: python scripts/create_admin.py <username> [--name "Full Name"] [--email you@example.com]
The password is prompted for and never echoed or stored in plain text.
"""
import argparse
import getpass

import _bootstrap  # noqa: F401

from pmp.db import init_db
from pmp.services.auth import AuthError, create_user_unchecked
from pmp.services.content import seed_all

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("username")
    ap.add_argument("--name", default="")
    ap.add_argument("--email", default=None)
    ap.add_argument("--role", default="super_admin", choices=["super_admin", "admin", "instructor", "student", "auditor"])
    a = ap.parse_args()
    init_db()
    seed_all()
    pw = getpass.getpass("Password: ")
    if pw != getpass.getpass("Confirm: "):
        raise SystemExit("Passwords do not match.")
    try:
        u = create_user_unchecked(a.username, pw, a.role, a.name, a.email)
        print(f"Created {u.role} '{u.username}'.")
    except AuthError as e:
        raise SystemExit(str(e))
