# Test report

**Date:** 8 December 2026
**Environment:** Windows 11, Python 3.15.2, Streamlit 1.68, SQLAlchemy 2.1, SQLite (temporary database per test)
**Command:** `python -m pytest -q`
**Result:** **77 passed, 0 failed, 0 skipped** (about 90 seconds)

The PMBOK test (`test_process_real_pmbok_sample`) runs only when the PDF is present at
`~/Downloads/PMBOK-Guide-8th-Edition_PDF.pdf` (or `PMBOK_PDF`). On any other machine it is skipped, which
pytest reports as a skip.

## Automated tests by area

| File | Tests | What it covers |
|---|---|---|
| `test_auth.py` | 12 | Argon2id hashing (no plaintext), password policy, no default credentials, bootstrap needs the token and an empty database, login success and failure, **lockout after 5 failed attempts**, disabled accounts, idle and absolute session expiry, logout, password change revokes sessions, reset-code flow, reset code cannot be used for another user |
| `test_rbac_and_isolation.py` | 8 | Full role/permission matrix, students cannot create users or view analytics, student data isolation, plan-item ownership, Admin cannot create Admin/Super Admin or disable a Super Admin, auditor sees aggregates only, analytics opt-out respected for Admin (Super Admin still sees all) |
| `test_learning_features.py` | 23 | ECO 2026 loaded completely (3 domains, 26 tasks, enablers), 2021 to 2026 version comparison, a complete lesson for every task, quality checks on question batch 001, no internal duplicates, counts never show the target as achieved, coverage not complete while questions are draft, filters, bookmarks and weak tasks, drafts excluded when not allowed, domain mocks use only that domain, full mock flow and report, SM-2, flashcard stats, 8-phase planner within workload, missed-session recovery (no day over the cap, no minutes lost), activity tracking and admin analytics, approximate active time ignores idle gaps, CSV/JSONL import parsing, import validation and duplicate detection, source attribution, review workflow permissions, update approval and rollback, personal data export and retention purge |
| `test_books.py` | 6 | Ownership attestation required, students cannot manage books, password-protected PDFs refused, blank and image-only pages flagged (never counted as read), section-to-ECO mapping, real PMBOK pages 150-165 processed and mapped to the right chapter |
| `test_app_and_deploy.py` | 28 | Required repository files, `.gitignore` protects secrets, books and databases, no hard-coded credentials in source, requirements cover the stack, Postgres URL normalisation, app starts and shows the bootstrap form on an empty database, invalid login message, **all 16 screens render for a Super Admin**, 4 student screens render, admin page not registered for students **and** refused by its own server-side guard |

## Bugs found by the tests and fixed

1. **Login lockout never triggered.** Failed attempts were recorded in a database transaction that the
   raised error then rolled back, so the counter stayed at zero. Fixed by committing the attempt before
   raising (`src/pmp/services/auth.py`).
2. **Missed-session recovery moved nothing** when every future day was already full. It now splits missed
   work into catch-up blocks of 15 minutes or more spread over several days, without exceeding 125% of the
   session length on any day. Work that still cannot fit stays marked as missed.
3. **AES-encrypted PDFs (including PMBOK 8) could not be opened.** These have no password but use AES.
   Added the `cryptography` dependency that pypdf needs.

## Manual browser check (local, throwaway test database)

I ran the app at `http://localhost:8765` with a separate test database and test accounts, then:

- signed in as a Super Admin and as a Student,
- opened all 16 screens (none showed an exception or error banner),
- answered a practice question wrongly and confirmed the explanation and the Mistake Notebook entry,
- generated a study plan through onboarding,
- started and submitted a 20-question mock, including the unanswered-question warning, and read the report,
- checked Admin analytics, the audit log and the processed-book view,
- confirmed the student sees no Admin section and none of the admin's practice data.

Issues found this way and fixed:

| Issue | Fix |
|---|---|
| All page names listed in the sidebar before sign-in (Streamlit auto-lists a `pages/` folder) | Moved screens to `views/`, hid the sidebar on the sign-in screen |
| "PMP Mastery" title wrapped mid-word on the sign-in card | Wider card, title kept on one line |
| KPI labels split mid-word on narrow screens | KPI cards now wrap onto a new row |
| 6 of 16 menu items hidden behind "View more" | Sidebar always shows every page |
| Times shown in UTC (e.g. 05:32 instead of 11:02) | Times, greeting and admin tables now use the viewer's browser time zone |
| Mock timer cut off ("0:2…") | Wider timer that turns red in the last 5 minutes |
| Mock "average time per question" divided by unanswered questions too | Averages answered questions only |
| Exam-pace hint hard-coded to the old 230-minute format | Calculated from the syllabus data (240 min / 180 Q = 80 s) |
| **Admin CSV export logged in the audit trail every time the Admin page opened** | Export is generated and audited only when an admin clicks "Prepare CSV export" |
| Long KPI values such as module names split mid-word | Long values use a smaller size; module names shown in plain words |

Also removed all 58 uses of a deprecated Streamlit parameter (`use_container_width`).

## Full PMBOK processing (real file)

`scripts/process_book.py` on `PMBOK-Guide-8th-Edition_PDF.pdf`, run against the test database:

| Metric | Result |
|---|---|
| Total pages | 401 |
| Processed (text extracted and classified) | 401 |
| Pending | 0 |
| Errors | 0 |
| Needing OCR | 0 |
| Pages with figures or tables detected | 193 |
| Pages with formulas detected | 5 |
| Time | about 19 seconds |
| Chapter notes written | 0 |
| Book-linked questions | 0 |

"Processed" means text was extracted and classified. It does not mean notes or questions exist for those
pages. The extracted text stays in `data/private/` and is git-ignored.

## Not tested

- **Postgres:** only URL handling is tested. All runs used SQLite. Test against a real Postgres database before going live.
- **Streamlit Community Cloud deployment:** not done. It needs a GitHub repository and your approval.
- **OIDC single sign-on:** needs a real identity provider.
- **AI-drafted chapter notes:** need an `ANTHROPIC_API_KEY`, which is not set.
- **Alembic on Postgres:** the migration was generated and applied on SQLite only.
- **Load, concurrency and accessibility:** not tested.
- **Content accuracy:** the 50 questions and 26 lessons have automated structure checks only. They are still
  drafts and need review by a qualified person.
