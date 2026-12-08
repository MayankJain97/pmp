# PMP Mastery

An exam-preparation platform for the PMI Project Management Professional (PMP) exam, built with Streamlit.
It follows the **PMP Examination Content Outline (ECO) effective July 2026** (3 domains, 26 tasks, enablers)
and keeps ECO tasks separate from PMBOK Guide knowledge, performance domains and methodologies.

> Not affiliated with or endorsed by PMI. "PMP", "PMI" and "PMBOK" are marks of the Project Management Institute.
> Mock exam scores are internal practice estimates, not official PMI scores or pass predictions.

## What is in it

| Area | What it does |
|---|---|
| Dashboard | Progress, weak tasks, due flashcards, next study items |
| Study planner | Onboarding, 8-phase plan, missed-session recovery (no day overloaded), final 7-day plan, 24-hour checklist |
| Syllabus | ECO outline, exam format, frameworks, version history with old-vs-new diff, honest coverage report, cited sources |
| Learning modules | One lesson per ECO task (26), each with predictive/agile/hybrid views, exam traps, revision notes, PMBOK page refs |
| Book workspace | Registers a book **you own**, processes it page by page (processed / pending / error / OCR-needed), maps sections to ECO tasks, chapter notes; never claims a book is read unless every page is |
| Visual learning | 17 diagrams (process flows, agile ceremonies, EVM, risk, stakeholder grids, ...) |
| Question bank | Filters, practice modes, bookmarks, ambiguity flags, confidence, timing, navigator, adaptive practice |
| Mock exams | Full (180 Q / 240 min, 2 breaks), short, quick, per-domain, untimed; domain and task report |
| Flashcards | SM-2 spaced repetition |
| Formula lab | 18 formulas with calculators and an EVM all-in-one |
| Mistake notebook | Every wrong answer, categorised, with re-practice |
| Source library | Catalogue with licence/access info; CSV/JSON/JSONL question import with validation and duplicate detection (imports kept separate from originals) |
| Update centre | Proposed content changes, Super Admin approval, rollback, PMI ECO change check |
| Admin | Users and roles, question review workflow, analytics (with privacy rules), audit log, retention controls |

### Roles

Super Admin, Admin, Instructor/Editor, Student, Read-only Auditor. Permissions are checked on the server side in
every service function (`src/pmp/rbac.py`), not only by hiding buttons. Students only ever see their own data.

## Content status (honest counts)

The app shows these numbers live on the Question Bank and Admin pages. At the time of writing:

- **Questions:** 50 original questions written for this project, all in **draft** status (0 reviewed, 0 approved, 0 published).
  The target is 2,000; it is shown separately and is not an achieved number.
- **Lessons:** 26, one for each ECO 2026 task.
- **Coverage:** a task counts as covered only with at least 5 approved questions, so every task currently shows as *not covered*.

## Run locally

Requires Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env        # then set ADMIN_BOOTSTRAP_TOKEN to a long random value
streamlit run app.py
```

On first start the database is empty: the sign-in screen offers a one-time **Create first Super Admin** form that
requires the bootstrap token from `.env`. There are no default usernames or passwords. You can also create the
first admin from the command line with `python scripts/create_admin.py`.

Without `DATABASE_URL` the app uses a local SQLite file in `data/` (git-ignored).

### Processing a book you own

```powershell
python scripts/process_book.py "C:\path\to\your-book.pdf" --title "PMBOK Guide" --edition 8th --publisher PMI --actor <your-admin-username> --i-own-this-book
```

Extracted page text is stored only under `data/private/` (git-ignored) and is shown only to signed-in users of your
own instance. Password-protected PDFs are refused; the app does not bypass DRM or access controls.

## Tests

```powershell
python -m pytest -q
```

See `TEST_REPORT.md` for the latest recorded run.

## Project layout

```
app.py                  entry point, sign-in, role-based navigation
views/                  16 screens (not named pages/, so Streamlit does not auto-list them before sign-in)
src/pmp/                config, db, models, rbac, security
src/pmp/services/       business logic (auth, questions, mocks, planner, books, analytics, ...)
src/pmp/ui/             theme and session helpers
data/                   syllabus, lessons, questions, formulas, sources (shipped content)
migrations/             Alembic migrations
scripts/                admin bootstrap, book processing, backup/restore
tests/                  pytest suite
```

Deployment: see [DEPLOYMENT.md](DEPLOYMENT.md).
