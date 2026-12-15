"""Settings loaded from environment variables, .env, or Streamlit secrets."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

def _project_root() -> Path:
    """The folder that holds data/ and app.py (normally two levels above this file, under src/)."""
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "data" / "syllabus").is_dir():
            return p
    return here.parents[2]


ROOT = _project_root()
DATA_DIR = ROOT / "data"
PRIVATE_DIR = DATA_DIR / "private"  # user books and extracted text, gitignored


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def _secret(name: str, default: str = "") -> str:
    if os.environ.get(name):
        return os.environ[name]
    try:
        import streamlit as st

        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return default


@dataclass(frozen=True)
class Settings:
    database_url: str
    bootstrap_token: str
    session_idle_minutes: int
    session_max_minutes: int
    anthropic_api_key: str
    anthropic_model: str
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


def clean_db_url(raw: str) -> str:
    """Tolerate common copy-paste extras: spaces, quotes, and the `psql '...'` wrapper some hosts show."""
    url = raw.strip()
    if url.lower().startswith("psql "):
        url = url[5:].strip()
    return url.strip("'\"").strip()


def get_settings() -> Settings:
    _load_dotenv()
    default_db = f"sqlite:///{(DATA_DIR / 'local.db').as_posix()}"
    url = clean_db_url(_secret("DATABASE_URL", default_db)) or default_db
    if url.startswith("sqlite:///data/"):
        url = f"sqlite:///{(ROOT / url[len('sqlite:///'):]).as_posix()}"
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return Settings(
        database_url=url,
        bootstrap_token=_secret("ADMIN_BOOTSTRAP_TOKEN"),
        session_idle_minutes=int(_secret("SESSION_IDLE_MINUTES", "30")),
        session_max_minutes=int(_secret("SESSION_MAX_MINUTES", "720")),
        anthropic_api_key=_secret("ANTHROPIC_API_KEY"),
        anthropic_model=_secret("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
    )
