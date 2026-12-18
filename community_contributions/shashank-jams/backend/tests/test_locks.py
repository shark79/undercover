"""Which rows a write locks on Postgres.

SQLite, in the tests, takes the whole file for every write, so a Postgres row lock is
checked two ways: the SQL the helpers send, through a recording connection, and a
spy on the helpers that each write must call, in order.
"""

from types import SimpleNamespace

import pytest

from backend import db, main

APP, OTHER = "APP-5001", "APP-5002"
ROLES = [
    {
        "title": "Engineer, Acme",
        "start": "2020-01",
        "end": "present",
        "kind": "full_time",
        "engineering": True,
        "ai_shipped": True,
    }
]


class Recorder:
    """A connection that records each statement and returns one row."""

    def __init__(self, dialect: str, row: dict | None = None) -> None:
        self.dialect = SimpleNamespace(name=dialect)
        self.row = row or {"application_id": "A"}
        self.sent: list[str] = []

    def execute(self, statement, params=None):
        self.sent.append(str(statement))
        return SimpleNamespace(mappings=lambda: SimpleNamespace(first=lambda: self.row))


def test_a_checked_application_is_locked_on_postgres_and_not_on_sqlite():
    for dialect, locked in (("postgresql", True), ("sqlite", False)):
        conn = Recorder(dialect)
        main.locked_row(conn, "A")  # type: ignore[arg-type]
        assert conn.sent[-1].endswith(" FOR UPDATE") is locked


def test_a_running_run_is_locked_before_its_status_is_read():
    conn = Recorder("postgresql", {"run_id": "R", "status": "running"})
    main.running_run(conn, "R")  # type: ignore[arg-type]
    assert conn.sent == [
        "SELECT 1 FROM runs WHERE run_id = :id FOR UPDATE",
        "SELECT * FROM runs WHERE run_id = :run_id",
    ]


def test_a_run_lock_is_shared_on_request_and_never_taken_on_sqlite():
    shared, sqlite = Recorder("postgresql"), Recorder("sqlite")
    db.lock_run(shared, "R", share=True)  # type: ignore[arg-type]
    db.lock_run(sqlite, "R")  # type: ignore[arg-type]
    assert shared.sent == ["SELECT 1 FROM runs WHERE run_id = :id FOR SHARE"]
    assert sqlite.sent == []


def test_starting_a_run_takes_its_lock_on_postgres_only():
    postgres, sqlite = Recorder("postgresql"), Recorder("sqlite")
    db.lock_run_starts(postgres)  # type: ignore[arg-type]
    db.lock_run_starts(sqlite)  # type: ignore[arg-type]
    assert postgres.sent == ["SELECT pg_advisory_xact_lock(:key)"]
    assert sqlite.sent == []


@pytest.fixture
def locks(monkeypatch):
    """Record each call to the lock helpers, in order: a run's with its mode."""
    taken: list[tuple] = []
    locked_row, lock_run = main.locked_row, db.lock_run

    def spy_row(conn, application_id):
        taken.append(("locked_row", application_id))
        return locked_row(conn, application_id)

    def spy_run(conn, run_id, share=False):
        taken.append(("lock_run", run_id, share))
        return lock_run(conn, run_id, share)

    monkeypatch.setattr(main, "locked_row", spy_row)
    monkeypatch.setattr(db, "lock_run", spy_run)
    return taken


def test_every_write_that_checks_an_application_locks_it_first(
    client, locks, make_screen
):
    a = f"/api/applications/{APP}"
    writes = [
        (f"{a}/start", {"thread_id": "t"}),
        (f"{a}/months", {"roles": ROLES}),
        (f"{a}/screen", make_screen()),
        (f"{a}/sign-off", {"recruiter_id": "REC-01"}),
        (f"{a}/release", None),
        (f"{a}/fail", {"error": "x"}),
    ]
    for path, body in writes:
        locks.clear()
        client.post(path, json=body)
        assert locks[:1] == [("locked_row", APP)], path


def test_a_write_in_a_run_locks_the_application_then_the_run(client, locks, new_run):
    run_id = new_run(at_once=2)
    r = f"/api/runs/{run_id}/applications/{OTHER}"
    writes = [
        (f"{r}/start", {"thread_id": "t"}),
        (f"{r}/carry-on", None),
        (f"{r}/park", None),
    ]
    for path, body in writes:
        locks.clear()
        client.post(path, json=body)
        assert locks[:2] == [("locked_row", OTHER), ("lock_run", run_id, False)], path
    locks.clear()
    client.post(f"/api/runs/{run_id}/finish", json={"client_retries": 0})
    assert locks == [("lock_run", run_id, False)]


def test_a_copys_screen_shares_its_evaluations_lock_after_the_copy(
    client, locks, new_run, make_screen
):
    run_id = new_run(kind="evaluation")
    copy = client.get(f"/api/runs/{run_id}").json()["applications"][0]["application_id"]
    r = f"/api/runs/{run_id}/applications/{copy}/start"
    assert client.post(r, json={"thread_id": "t"}).status_code == 200
    client.post(f"/api/applications/{copy}/months", json={"roles": ROLES})
    locks.clear()
    reply = client.post(f"/api/applications/{copy}/screen", json=make_screen())
    assert reply.status_code == 200, reply.text
    assert locks[:2] == [("locked_row", copy), ("lock_run", run_id, True)]


def test_appends_lock_nothing(client, locks, new_run):
    run_id = new_run()
    client.post(f"/api/applications/{APP}/steps", json={"kind": "read", "detail": "x"})
    model_call = {"input_tokens": 1, "output_tokens": 1, "cost": 0, "seconds": 1}
    client.post(
        "/api/model-calls", json={"application_id": APP, "run_id": run_id, **model_call}
    )
    span = {"started_at": db.now(), "finished_at": db.now()}
    client.post("/api/work", json={"application_id": APP, "run_id": run_id, **span})
    assert locks == []
