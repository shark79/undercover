import threading

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.pool import QueuePool

from backend import db, main
from backend.main import app
from backend.schemas import StartScreening
from backend.tests.test_screening import start, submit


def waiting(client):
    return [
        a for a in client.get("/api/applications").json() if a["status"] == "waiting"
    ]


def test_each_test_gets_its_own_database(tmp_path, monkeypatch):
    for name in ("first.db", "second.db"):
        monkeypatch.setenv("RESUMESCREENER_DB", str(tmp_path / name))
        with TestClient(app) as client:
            assert len(waiting(client)) == 25
            client.post("/api/applications/APP-5001/start", json={"thread_id": "t"})
    assert (tmp_path / "first.db").exists()
    assert (tmp_path / "second.db").exists()


def test_the_supabase_engine_is_psycopg_with_four_connections_and_our_schema(
    monkeypatch,
):
    seen = {}

    def connect(*_, **kwargs):
        seen.update(kwargs)
        raise RuntimeError("no network in tests")

    monkeypatch.setattr(psycopg, "connect", connect)
    engine = db.postgres_engine("postgresql://user:pw@pooler.example:5432/postgres")
    assert engine.dialect.driver == "psycopg"
    assert isinstance(engine.pool, QueuePool)
    assert engine.pool.size() == 4
    assert engine.pool._max_overflow == 0  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(RuntimeError, match="no network"):
        engine.connect()
    assert seen["options"] == "-c search_path=resumescreener"


def test_two_starts_of_one_application_at_once_give_one_success(client):
    barrier = threading.Barrier(2)
    outcomes = []

    def start():
        barrier.wait()
        try:
            main.start_screening("APP-5001", StartScreening(thread_id="t"))
            outcomes.append(200)
        except HTTPException as refusal:
            outcomes.append(refusal.status_code)

    threads = [threading.Thread(target=start) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == [200, 409]


def test_the_latest_run_is_the_newest_of_three(client):
    ids = []
    for _ in range(3):
        run = client.post("/api/runs", json={"cap": 1}).json()
        client.post(f"/api/runs/{run['run_id']}/finish", json={"summary": "Done"})
        ids.append(run["run_id"])
    assert client.get("/api/runs/latest").json()["run_id"] == ids[-1]


def test_a_read_does_not_wait_for_a_write_in_progress(client):
    with db.connection() as conn:
        db.write(conn, "UPDATE applications SET status = 'decided'")
        with db.reader() as other:
            row = db.one_row(other, "SELECT COUNT(*) AS n FROM applications")
            assert row
            assert row["n"] == 25


def test_reseeding_resets_a_worked_queue(client, make_screen):
    start(client, "APP-5001")
    assert submit(client, "APP-5001", make_screen("reject")).status_code == 200
    signed = client.post(
        "/api/applications/APP-5001/sign-off", json={"recruiter_id": "REC-01"}
    )
    assert signed.json()["sign_off"]
    assert client.post("/api/runs", json={"cap": 1}).status_code == 200
    db.reseed()
    assert len(waiting(client)) == 25
    body = client.get("/api/applications/APP-5001").json()
    assert (body["screen"], body["months"], body["sign_off"]) == (None, None, None)
    assert client.get("/api/applications/APP-5001/steps").json() == []
    assert client.get("/api/runs/latest").json() is None
