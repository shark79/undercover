import re
from pathlib import Path

from backend import db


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


def sources(*folders):
    root = Path(__file__).resolve().parents[2]
    for folder in folders:
        for path in (root / folder).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".md"}:
                yield path


def test_only_the_seed_opens_the_data_folder_of_answer_keys():
    here = Path(__file__).resolve()
    forbidden = "eval" + "s"
    named = {
        p.name
        for p in sources("backend", "agent")
        if p != here and forbidden in p.read_text(encoding="utf-8")
    }
    assert named == {"db.py"}


def test_only_the_scorer_reads_the_answers_table():
    named = {
        p.name
        for p in sources("backend", "agent")
        if "tests" not in p.parts and re.search(r"(FROM|JOIN) answers", p.read_text())
    }
    assert named == {"evaluations.py"}
