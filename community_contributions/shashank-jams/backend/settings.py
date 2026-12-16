"""The one place the backend reads its environment, each value when it is asked for."""

import os
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent / "resumescreener.db"
DEFAULT_AGENT = "http://127.0.0.1:8102"


def database_url() -> str | None:
    """Return the Supabase connection string, or None to use SQLite."""
    return os.getenv("DATABASE_URL") or None


def sqlite_path() -> str:
    """Return the SQLite file the backend uses without DATABASE_URL."""
    return os.getenv("RESUMESCREENER_DB") or str(DEFAULT_DB)


def agent_url() -> str:
    """Return the address of the agent's service."""
    return os.getenv("RESUMESCREENER_AGENT") or DEFAULT_AGENT
