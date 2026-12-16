"""The SQLite store, seeded from data/ the first time it is created."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DEFAULT_DB = Path(__file__).resolve().parent / "resumescreener.db"
INTERRUPTED = "The screen was interrupted when the backend stopped."
RUN_STOPPED = "The run stopped: the backend restarted before it finished."
MAX_ATTEMPTS = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    application_id TEXT PRIMARY KEY,
    submitted_on TEXT NOT NULL,
    status TEXT NOT NULL,
    record TEXT NOT NULL,
    released_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    run_id TEXT
);
CREATE TABLE IF NOT EXISTS screens (
    application_id TEXT PRIMARY KEY,
    record TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS months (
    application_id TEXT PRIMARY KEY,
    record TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS steps (
    step_id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sign_offs (
    application_id TEXT PRIMARY KEY,
    recruiter_id TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    cap INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    todos TEXT NOT NULL DEFAULT '[]',
    summary TEXT,
    started TEXT NOT NULL DEFAULT '[]'
);
"""


def now() -> str:
    """Return the current time in ISO 8601, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def load(name: str) -> Any:
    """Load one of Company XYZ's data files."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


@cache
def candidates() -> dict[str, Any]:
    """Return the candidates by id."""
    return {c["candidate_id"]: c for c in load("candidates.json")}


@cache
def recruiters() -> list[dict[str, Any]]:
    """Return the recruiters."""
    return load("recruiters.json")


@cache
def requisitions() -> dict[str, Any]:
    """Return the requisitions by id."""
    return {r["requisition_id"]: r for r in load("requisitions.json")}


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    """Open the database in one transaction holding the write lock, commit on success.

    Taking the lock first means every check-then-write is atomic, whichever
    endpoint writes the rows.
    """
    conn = sqlite3.connect(os.getenv("RESUMESCREENER_DB") or DEFAULT_DB)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def add_step(conn: sqlite3.Connection, application_id: str, kind: str, detail: str):
    """Record one step on an application."""
    conn.execute(
        "INSERT INTO steps (application_id, at, kind, detail) VALUES (?, ?, ?, ?)",
        (application_id, now(), kind, detail),
    )


def fail_attempt(conn: sqlite3.Connection, application_id: str, error: str) -> None:
    """Record a failed screen: back to waiting, or left for a recruiter at the limit."""
    add_step(conn, application_id, "error", error)
    conn.execute("DELETE FROM months WHERE application_id = ?", (application_id,))
    conn.execute(
        "UPDATE applications SET attempts = attempts + 1,"
        " status = CASE WHEN attempts + 1 < ? THEN 'waiting'"
        " ELSE 'left_for_recruiter' END"
        " WHERE application_id = ?",
        (MAX_ATTEMPTS, application_id),
    )


def init() -> None:
    """Create and seed the database if needed, and requeue interrupted screens."""
    with connection() as conn:
        conn.executescript(SCHEMA)
        if not conn.execute("SELECT 1 FROM applications").fetchone():
            conn.executemany(
                "INSERT INTO applications"
                " (application_id, submitted_on, status, record)"
                " VALUES (?, ?, 'waiting', ?)",
                [
                    (a["application_id"], a["submitted_on"], json.dumps(a))
                    for a in load("applications.json")
                ],
            )
        stuck = conn.execute(
            "SELECT application_id FROM applications WHERE status = 'in_progress'"
        ).fetchall()
        for row in stuck:
            fail_attempt(conn, row["application_id"], INTERRUPTED)
        conn.execute(
            "UPDATE runs SET finished_at = ?, summary = ? WHERE finished_at IS NULL",
            (now(), RUN_STOPPED),
        )


@cache
def company() -> dict[str, Any]:
    """Return the company settings."""
    return load("company.json")
