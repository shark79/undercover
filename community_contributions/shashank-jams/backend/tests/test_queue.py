from pathlib import Path

from fastapi.testclient import TestClient

from backend import db
from backend.main import app


def test_queue_is_seeded_in_order(client):
    queue = client.get("/api/applications").json()
    assert len(queue) == 25
    assert queue[0]["application_id"] == "APP-5001"
    assert {a["status"] for a in queue} == {"waiting"}
    assert queue == sorted(
        queue, key=lambda a: (a["submitted_on"], a["application_id"])
    )


def test_get_application(client):
    body = client.get("/api/applications/APP-5001").json()
    assert body["requisition_id"] == "REQ-7001"
    assert body["max_attempts"] == db.MAX_ATTEMPTS
    assert body["resume_text"]
    assert body["screen"] is None
    assert body["sign_off"] is None


def test_missing_application(client):
    assert client.get("/api/applications/APP-0000").status_code == 404
    assert client.get("/api/applications/APP-0000/history").status_code == 404


def test_history_has_no_contact_details(client):
    history = client.get("/api/applications/APP-5024/history").json()
    assert len(history) == 1
    assert history[0]["outcome"] == "rejected"
    assert not {"name", "email", "phone"} & set(history[0])


def test_recruiters(client):
    recruiters = {r["recruiter_id"]: r for r in client.get("/api/recruiters").json()}
    assert set(recruiters) == {"REC-01", "REC-02", "REC-03"}
    assert not recruiters["REC-03"]["can_sign_off_rejections"]
    assert "email" not in recruiters["REC-01"]


def test_seeding_once(client):
    with db.connection() as conn:
        db.write(conn, "UPDATE applications SET status = 'decided'")
    db.init()
    assert {a["status"] for a in client.get("/api/applications").json()} == {"decided"}


def restart(tmp_path, monkeypatch, attempts):
    monkeypatch.setenv("RESUMESCREENER_DB", str(tmp_path / "restart.db"))
    db.init()
    with db.connection() as conn:
        db.write(
            conn,
            "UPDATE applications SET status = 'in_progress', attempts = :attempts"
            " WHERE application_id = 'APP-5002'",
            attempts=attempts,
        )
        db.write(
            conn,
            "INSERT INTO runs (run_id, number, cap, started_at)"
            " VALUES ('r1', 1, 3, 'now')",
        )
    with TestClient(app) as client:
        return client


def test_restart_requeues_an_interrupted_screen(tmp_path, monkeypatch):
    client = restart(tmp_path, monkeypatch, 0)
    body = client.get("/api/applications/APP-5002").json()
    assert (body["status"], body["attempts"]) == ("waiting", 1)
    with db.connection() as conn:
        step = db.one_row(
            conn, "SELECT kind, detail FROM steps WHERE application_id = 'APP-5002'"
        )
    assert step
    assert (step["kind"], step["detail"]) == ("error", db.INTERRUPTED)


def test_restart_leaves_a_second_failure_for_a_recruiter(tmp_path, monkeypatch):
    client = restart(tmp_path, monkeypatch, 1)
    body = client.get("/api/applications/APP-5002").json()
    assert (body["status"], body["attempts"]) == ("left_for_recruiter", 2)


def test_restart_finishes_an_unfinished_run(tmp_path, monkeypatch):
    client = restart(tmp_path, monkeypatch, 0)
    run = client.get("/api/runs/latest").json()
    assert run["finished_at"]
    assert run["summary"].startswith("The run stopped:")


def test_nothing_reads_the_answer_key():
    here = Path(__file__).resolve()
    root = here.parents[2]
    forbidden = "eval" + "s"
    for folder in ("backend", "agent"):
        for path in (root / folder).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".md"} and path != here:
                assert forbidden not in path.read_text(encoding="utf-8"), path
