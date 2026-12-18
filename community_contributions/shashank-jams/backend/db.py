"""The store: SQLite, or Supabase's Postgres when DATABASE_URL is set.

The same SQL runs on both. On Postgres every table sits in the `resumescreener`
schema, set as the search path on each connection.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Column,
    Connection,
    Engine,
    Float,
    Integer,
    MetaData,
    RowMapping,
    Table,
    Text,
    create_engine,
    event,
    make_url,
    text,
)

from backend import settings

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MAX_ATTEMPTS = 2
SCHEMA = "resumescreener"
POOL_SIZE = 4
POOL_TIMEOUT = 300
RUN_STARTS = 7101
READ_ONLY = "read_only"

metadata = MetaData()


def record_table(name: str) -> Table:
    """A table holding one JSON record per application."""
    return Table(
        name,
        metadata,
        Column("application_id", Text, primary_key=True),
        Column("record", Text, nullable=False),
        Column("created_at", Text, nullable=False),
    )


Table(
    "applications",
    metadata,
    Column("application_id", Text, primary_key=True),
    Column("submitted_on", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("record", Text, nullable=False),
    Column("released_at", Text),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("run_id", Text),
    Column("thread_id", Text),
    Column("parked", Integer, nullable=False, server_default="0"),
    Column("copy_of", Text),
)
record_table("screens")
record_table("months")
Table(
    "steps",
    metadata,
    Column("step_id", Integer, primary_key=True, autoincrement=True),
    Column("application_id", Text, nullable=False),
    Column("at", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("detail", Text, nullable=False),
    sqlite_autoincrement=True,
)
Table(
    "sign_offs",
    metadata,
    Column("application_id", Text, primary_key=True),
    Column("recruiter_id", Text, nullable=False),
    Column("at", Text, nullable=False),
)
Table(
    "runs",
    metadata,
    Column("run_id", Text, primary_key=True),
    Column("number", Integer, nullable=False),
    Column("kind", Text, nullable=False),
    Column("at_once", Integer, nullable=False),
    Column("set_name", Text),
    Column("tiny", Integer),
    Column("model", Text, nullable=False),
    Column("effort", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("client_retries", Integer),
    Column("summary", Text),
    Column("started_at", Text, nullable=False),
    Column("finished_at", Text),
)

Table(
    "model_calls",
    metadata,
    Column("call_id", Integer, primary_key=True, autoincrement=True),
    Column("application_id", Text, nullable=False),
    Column("run_id", Text),
    Column("at", Text, nullable=False),
    Column("input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False),
    Column("cost", Float, nullable=False),
    Column("seconds", Float, nullable=False),
    sqlite_autoincrement=True,
)
Table(
    "work",
    metadata,
    Column("work_id", Integer, primary_key=True, autoincrement=True),
    Column("application_id", Text, nullable=False),
    Column("run_id", Text),
    Column("started_at", Text, nullable=False),
    Column("finished_at", Text, nullable=False),
    sqlite_autoincrement=True,
)

# The two labelled sets an evaluation copies: the applications, and the recruiters'
# decisions on them. Only backend/evaluations.py reads `answers`.
Table(
    "labelled_applications",
    metadata,
    Column("set_name", Text, primary_key=True),
    Column("application_id", Text, primary_key=True),
    Column("tiny", Integer, nullable=False),
    Column("record", Text, nullable=False),
)
Table(
    "answers",
    metadata,
    Column("set_name", Text, primary_key=True),
    Column("application_id", Text, primary_key=True),
    Column("record", Text, nullable=False),
)
LABELLED = {
    "evaluation": ("applications.json", "evals/decisions.json"),
    "held_out": ("evals/held_out_applications.json", "evals/held_out_decisions.json"),
}

_engine: Engine | None = None


def now() -> str:
    """Return the current time in ISO 8601, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def seconds_between(start: str, end: str) -> float:
    """Return the seconds from one ISO time to another."""
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def cost_by_application(conn: Connection, run_id: str) -> dict[str, float]:
    """Return each application's model cost in a run, failed attempts included."""
    rows = all_rows(
        conn,
        "SELECT application_id, SUM(cost) AS cost FROM model_calls"
        " WHERE run_id = :run_id GROUP BY application_id",
        run_id=run_id,
    )
    return {r["application_id"]: r["cost"] for r in rows}


def work_spans(conn: Connection, run_id: str) -> list[RowMapping]:
    """Return a run's work spans: started, finished, and whose."""
    return all_rows(
        conn,
        "SELECT application_id, started_at, finished_at FROM work"
        " WHERE run_id = :run_id",
        run_id=run_id,
    )


def seconds_by_application(spans: list[RowMapping]) -> dict[str, float]:
    """Sum each application's spans: a wait for a sign-off falls between them."""
    seconds: dict[str, float] = {}
    for span in spans:
        spent = seconds_between(span["started_at"], span["finished_at"])
        seconds[span["application_id"]] = seconds.get(span["application_id"], 0) + spent
    return seconds


def elapsed(spans: list[RowMapping]) -> float | None:
    """Return the seconds from the first span's start to the last one's end."""
    if not spans:
        return None
    return seconds_between(
        min(s["started_at"] for s in spans), max(s["finished_at"] for s in spans)
    )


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


@cache
def company() -> dict[str, Any]:
    """Return the company settings."""
    return load("company.json")


def postgres_engine(url: str) -> Engine:
    """An engine on Supabase: psycopg, at most 4 connections, our schema first."""
    return create_engine(
        make_url(url).set(drivername="postgresql+psycopg"),
        pool_size=POOL_SIZE,
        max_overflow=0,
        pool_timeout=POOL_TIMEOUT,
        pool_pre_ping=True,
        connect_args={"options": f"-c search_path={SCHEMA}"},
    )


def sqlite_engine(path: str) -> Engine:
    """An engine on a SQLite file that takes the write lock as each write begins."""
    engine = create_engine(
        f"sqlite:///{path}",
        pool_size=POOL_SIZE,
        max_overflow=0,
        pool_timeout=POOL_TIMEOUT,
    )

    @event.listens_for(engine, "connect")
    def take_over_begin(dbapi_connection, _):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def begin_immediate(conn):
        read_only = conn.get_execution_options().get(READ_ONLY)
        conn.exec_driver_sql("BEGIN" if read_only else "BEGIN IMMEDIATE")

    return engine


def engine() -> Engine:
    """Return the engine that init() built."""
    if _engine is None:
        raise RuntimeError("The database is not initialised; call db.init() first")
    return _engine


@contextmanager
def connection() -> Iterator[Connection]:
    """Open one transaction for a write, and commit on success.

    On Postgres it takes no lock: a write that checks state first locks the rows it
    checks (`main.locked_row`, `lock_run`). On SQLite, BEGIN IMMEDIATE takes the file.
    """
    with engine().begin() as conn:
        yield conn


def on_postgres(conn: Connection) -> bool:
    """Say whether a connection is to Postgres, which has row locks."""
    return conn.dialect.name == "postgresql"


def lock_run(conn: Connection, run_id: str, share: bool = False) -> None:
    """Lock a run's row until commit, on Postgres, before its status is checked.

    Shared, writes that only read the run's status don't wait for each other, only
    for a write that changes it. On SQLite, BEGIN IMMEDIATE has already taken the file.
    """
    if not on_postgres(conn):
        return
    if share:
        sql = "SELECT 1 FROM runs WHERE run_id = :id FOR SHARE"
    else:
        sql = "SELECT 1 FROM runs WHERE run_id = :id FOR UPDATE"
    conn.execute(text(sql), {"id": run_id})


def lock_run_starts(conn: Connection) -> None:
    """Take the lock that starting a run holds, on Postgres: there's no row to lock."""
    if on_postgres(conn):
        conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": RUN_STARTS})


@contextmanager
def reader() -> Iterator[Connection]:
    """Open one read-only transaction, with no lock, that reads one moment.

    SQLite's deferred BEGIN holds one snapshot; on Postgres, REPEATABLE READ does,
    so a status never comes back with another moment's screen or sign-off.
    """
    with engine().connect() as conn:
        conn.execution_options(**{READ_ONLY: True})
        if conn.dialect.name == "postgresql":
            conn.execution_options(isolation_level="REPEATABLE READ")
        with conn.begin():
            yield conn


def all_rows(conn: Connection, sql: str, **params: Any) -> list[RowMapping]:
    """Run a query and return every row."""
    return list(conn.execute(text(sql), params).mappings())


def one_row(conn: Connection, sql: str, **params: Any) -> RowMapping | None:
    """Run a query and return its first row, or None."""
    return conn.execute(text(sql), params).mappings().first()


def write(conn: Connection, sql: str, **params: Any) -> None:
    """Run a statement that changes rows."""
    conn.execute(text(sql), params)


def add_step(
    conn: Connection, application_id: str, kind: str, detail: str
) -> RowMapping:
    """Record one step on an application, and return it."""
    sql = (
        "INSERT INTO steps (application_id, at, kind, detail)"
        " VALUES (:id, :at, :kind, :detail)"
        " RETURNING step_id, application_id, at, kind, detail"
    )
    params = {"id": application_id, "at": now(), "kind": kind, "detail": detail}
    return conn.execute(text(sql), params).mappings().one()


def fail_attempt(conn: Connection, application_id: str, error: str) -> None:
    """Record a failed screen: back to waiting, or left for a recruiter at the limit."""
    add_step(conn, application_id, "error", error)
    write(conn, "DELETE FROM months WHERE application_id = :id", id=application_id)
    write(
        conn,
        "UPDATE applications SET attempts = attempts + 1, parked = 0,"
        " status = CASE WHEN attempts + 1 < :limit THEN 'waiting'"
        " ELSE 'left_for_recruiter' END"
        " WHERE application_id = :id",
        limit=MAX_ATTEMPTS,
        id=application_id,
    )


def build_engine() -> Engine:
    """Build the engine for SQLite, or for Supabase."""
    url = settings.database_url()
    return (
        sqlite_engine(settings.sqlite_path()) if url is None else postgres_engine(url)
    )


def seed(conn: Connection) -> None:
    """Fill an empty queue from data/applications.json, and the labelled sets."""
    if not one_row(conn, "SELECT 1 FROM applications"):
        for a in load("applications.json"):
            write(
                conn,
                "INSERT INTO applications (application_id, submitted_on, status,"
                " record) VALUES (:id, :submitted_on, 'waiting', :record)",
                id=a["application_id"],
                submitted_on=a["submitted_on"],
                record=json.dumps(a),
            )
    if not one_row(conn, "SELECT 1 FROM labelled_applications"):
        seed_labelled(conn)


def seed_labelled(conn: Connection) -> None:
    """Store each labelled set, and its answer key apart from the applications.

    `tiny` is copied onto the application, so picking the tiny set never reads the key.
    """
    for set_name, (applications, key) in LABELLED.items():
        answers = {k["application_id"]: k for k in load(key)}
        for a in load(applications):
            answer = answers[a["application_id"]]
            params = {"set": set_name, "id": a["application_id"]}
            write(
                conn,
                "INSERT INTO labelled_applications (set_name, application_id, tiny,"
                " record) VALUES (:set, :id, :tiny, :record)",
                tiny=int(answer["tiny"]),
                record=json.dumps(a),
                **params,
            )
            write(
                conn,
                "INSERT INTO answers (set_name, application_id, record)"
                " VALUES (:set, :id, :record)",
                record=json.dumps(answer),
                **params,
            )


def connect() -> None:
    """Build the engine from the settings as they are now, closing any old one."""
    global _engine  # noqa: PLW0603  rebuilt from the settings on each start
    if _engine is not None:
        _engine.dispose()
    _engine = build_engine()


def init() -> None:
    """Connect, and create and seed the store if needed.

    Work left in progress stays as it is: the agent carries it on.
    """
    connect()
    with connection() as conn:
        if conn.dialect.name == "postgresql":
            write(conn, f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
        metadata.create_all(conn)
        seed(conn)


def reseed() -> None:
    """Delete everything, the agent's saved threads included, and seed afresh."""
    connect()
    with engine().begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        else:
            metadata.drop_all(conn)
    init()
