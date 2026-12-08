# Deploying PMP Mastery

This guide puts the app on **Streamlit Community Cloud** with a **managed Postgres** database.
Nothing in the repository contains credentials; every secret goes into Streamlit's secrets panel.

## 1. Before you push

- Check `git status` shows no `.env`, `.streamlit/secrets.toml`, `*.db`, `*.pdf` or anything under `data/private/`.
  All of these are in `.gitignore`. Book text extracted from PDFs you own must never be committed.
- Run the tests: `python -m pytest -q`.

## 2. Create the GitHub repository

1. Create a **private** repository on GitHub (for example `pmp-mastery`).
2. From the project folder:

```powershell
git init
git add .
git commit -m "PMP Mastery initial version"
git branch -M main
git remote add origin https://github.com/<you>/pmp-mastery.git
git push -u origin main
```

## 3. Create a Postgres database

Any hosted Postgres works (for example Neon, Supabase, Railway, or a cloud provider's managed Postgres).
Create a database and copy its connection string, for example:

```
postgresql://USER:PASSWORD@HOST:5432/DBNAME?sslmode=require
```

`postgres://` and `postgresql://` URLs are both accepted; the app converts them to the psycopg 3 driver.

Streamlit Community Cloud has no persistent disk, so **do not rely on SQLite there**: data would be lost on restart.

## 4. Deploy on Streamlit Community Cloud

1. Sign in at https://share.streamlit.io with your GitHub account.
2. **Create app** → pick the repository, branch `main`, main file **`app.py`**.
3. Under **Advanced settings**, choose Python 3.12 (or newer) and paste the secrets:

```toml
DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/DBNAME?sslmode=require"
ADMIN_BOOTSTRAP_TOKEN = "a-long-random-value-only-you-know"
SESSION_IDLE_MINUTES = "30"
SESSION_MAX_MINUTES = "720"
# Optional: AI drafting of chapter notes in the Book Workspace (output is saved as draft for review)
# ANTHROPIC_API_KEY = "..."
# ANTHROPIC_MODEL = "..."
```

   Generate the bootstrap token with, for example, `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

4. Deploy. On first start the app creates its tables and loads the shipped content (syllabus, lessons, questions,
   sources, formulas, mock templates). This is idempotent: restarts do not duplicate content.

### Optional: schema migrations with Alembic

The app creates missing tables on start. For controlled schema changes on Postgres, run from your machine:

```powershell
$env:DATABASE_URL = "postgresql://..."
alembic upgrade head
```

New migrations: `alembic revision --autogenerate -m "describe change"`, review the file, then `alembic upgrade head`.

## 5. Create the first Super Admin

Open the app URL. Because the database has no users, the sign-in screen shows **Create the first Super Admin**.
Enter the `ADMIN_BOOTSTRAP_TOKEN` value, a username and a strong password (at least 10 characters with letters
and digits). The form disappears as soon as one user exists.

After that, create other accounts from **Admin → Users**. New accounts must change their password on first sign-in.
Remove or rotate `ADMIN_BOOTSTRAP_TOKEN` in the secrets once the first admin exists.

### Optional: single sign-on (OIDC)

Add an `[auth]` block to the secrets (see `.streamlit/secrets.toml.example`). Only users whose email matches an
existing, active account can sign in this way; SSO does not create accounts.

## 6. Verify the deployment

Sign in as the Super Admin and check:

- [ ] Dashboard loads with no error.
- [ ] Syllabus → Outline shows 3 domains and 26 tasks; Sources lists the PMI ECO citation.
- [ ] Question Bank shows the counts by status (generated / draft / reviewed / approved / rejected / published) and
      the 2,000 target separately.
- [ ] Create a test student, sign in as them in a private window, answer a question, and confirm it shows in
      Mistake Notebook / My Progress for that student only.
- [ ] As the student, open the Admin page URL: access must be refused.
- [ ] Admin → Audit log shows the account creation and sign-ins.
- [ ] Enter a wrong password 5 times for a test account: the 6th attempt must say "Too many failed attempts".

## 7. Books on a hosted instance

Book processing writes page text to `data/private/`, which on Streamlit Cloud is temporary disk. Process books on
your own machine (see README) for personal study. Only host extracted text if your licence for the book allows it.

## 8. Backups

```powershell
$env:DATABASE_URL = "postgresql://..."
python scripts/backup.py          # writes backups/pmp_backup_<timestamp>.json (git-ignored)
python scripts/restore.py backups/pmp_backup_<timestamp>.json
```

Also turn on your Postgres provider's automatic backups. Keep backup files private: they contain user data.

## 9. Updating

Push to `main`; Streamlit Cloud redeploys automatically. New question batches in `data/questions/batch_*.json` are
loaded as **draft** on next start and must be reviewed and approved in Admin → Question review before students see
them in approved-only modes.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `could not translate host name` | Check `DATABASE_URL` in secrets; include `?sslmode=require` for most hosts |
| Bootstrap form says token is wrong | The value must match `ADMIN_BOOTSTRAP_TOKEN` exactly; reboot the app after changing secrets |
| Bootstrap form missing | A user already exists; sign in, or reset via `python scripts/create_admin.py` against the same database |
| Data disappeared after restart | You are on SQLite; set `DATABASE_URL` to Postgres |
