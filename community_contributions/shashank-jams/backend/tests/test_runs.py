import threading
import time
from concurrent.futures import ThreadPoolExecutor

from backend import db

BODY = {
    "kind": "dispatch",
    "at_once": 3,
    "set": None,
    "tiny": None,
    "model": "openai/gpt-6-luna",
    "effort": "low",
}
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


def start_run(client, **over):
    return client.post("/api/runs", json={**BODY, **over})


def finish(client, run_id, retries=0):
    return client.post(f"/api/runs/{run_id}/finish", json={"client_retries": retries})


def run_start(client, run_id, application_id):
    return client.post(
        f"/api/runs/{run_id}/applications/{application_id}/start",
        json={"thread_id": f"t-{application_id}"},
    )


def carry_on(client, run_id, application_id):
    return client.post(f"/api/runs/{run_id}/applications/{application_id}/carry-on")


def park(client, run_id, application_id):
    return client.post(f"/api/runs/{run_id}/applications/{application_id}/park")


def status_of(client, application_id):
    return client.get(f"/api/applications/{application_id}").json()["status"]


def work(client, run_id):
    return client.get(f"/api/runs/{run_id}/work").json()


def screen(client, application_id, screen_body):
    client.post(f"/api/applications/{application_id}/months", json={"roles": ROLES})
    reply = client.post(f"/api/applications/{application_id}/screen", json=screen_body)
    assert reply.status_code == 200, reply.text


def test_a_run_from_start_to_finish(client):
    assert client.get("/api/runs/latest-dispatch").json() is None
    run = start_run(client).json()
    assert (run["kind"], run["at_once"], run["status"]) == ("dispatch", 3, "running")
    assert (run["model"], run["effort"], run["number"]) == (
        "openai/gpt-6-luna",
        "low",
        1,
    )
    assert (run["set"], run["tiny"], run["client_retries"]) == (None, None, None)
    assert run["finished_at"] is None
    assert client.get("/api/runs/latest-dispatch").json() == run
    done = finish(client, run["run_id"], 4).json()
    assert (done["status"], done["client_retries"]) == ("finished", 4)
    assert done["finished_at"]
    assert done["summary"]
    assert client.get("/api/runs/latest-dispatch").json() == done
    assert start_run(client).json()["number"] == 2


def test_run_rules(client):
    assert start_run(client, at_once=0).status_code == 422
    assert start_run(client, at_once=26).status_code == 422
    assert start_run(client, kind="queue").status_code == 422
    for field in BODY:
        without = {k: v for k, v in BODY.items() if k != field}
        assert client.post("/api/runs", json=without).status_code == 422, field
    run = start_run(client).json()
    refused = start_run(client)
    assert refused.status_code == 409
    assert finish(client, run["run_id"]).status_code == 200
    assert finish(client, run["run_id"]).status_code == 409
    assert client.post("/api/runs/x/finish", json={}).status_code == 422
    assert start_run(client).status_code == 200


def test_an_unknown_run_is_404(client):
    assert finish(client, "nope").status_code == 404
    assert client.get("/api/runs/nope").status_code == 404
    assert client.get("/api/runs/nope/work").status_code == 404
    assert run_start(client, "nope", "APP-5001").status_code == 404
    assert carry_on(client, "nope", "APP-5001").status_code == 404
    assert park(client, "nope", "APP-5001").status_code == 404


def test_the_latest_dispatch_is_never_an_evaluation(client):
    dispatch = start_run(client).json()
    finish(client, dispatch["run_id"])
    evaluation = start_run(client, kind="evaluation", set="evaluation", tiny=False)
    assert evaluation.json()["kind"] == "evaluation"
    assert (
        client.get("/api/runs/latest-dispatch").json()["run_id"] == (dispatch["run_id"])
    )


def test_stop_running_runs_stops_the_running_one_and_frees_the_next_start(client):
    run = start_run(client).json()
    assert client.post("/api/runs/stop-running").json() == {"count": 1}
    stopped = client.get(f"/api/runs/{run['run_id']}").json()
    assert (stopped["status"], stopped["finished_at"]) == ("stopped", None)
    assert client.post("/api/runs/stop-running").json() == {"count": 0}
    assert start_run(client).status_code == 200


def test_a_run_screens_up_to_n_applications_at_once(client, new_run):
    run_id = new_run(2)
    assert run_start(client, run_id, "APP-5001").json()["status"] == "in_progress"
    assert run_start(client, run_id, "APP-5002").status_code == 200
    third = run_start(client, run_id, "APP-5003")
    assert third.status_code == 409
    assert third.json()["detail"] == (
        "2 applications are being screened; this run allows 2 at once"
    )
    assert run_start(client, run_id, "APP-5001").status_code == 409
    client.post("/api/applications/APP-5001/fail", json={"error": "boom"})
    assert run_start(client, run_id, "APP-5003").status_code == 200


def test_two_parallel_starts_at_n_1_let_only_one_through(client, new_run):
    run_id = new_run(1)
    with ThreadPoolExecutor(2) as pool:
        codes = list(
            pool.map(
                lambda a: run_start(client, run_id, a).status_code,
                ["APP-5001", "APP-5002"],
            )
        )
    assert sorted(codes) == [200, 409]


def test_start_in_a_run_checks_the_run_and_the_application(client, new_run):
    run_id = new_run()
    assert run_start(client, run_id, "APP-0000").status_code == 404
    finish(client, run_id)
    assert run_start(client, run_id, "APP-5001").status_code == 409


def test_a_screened_application_takes_no_slot(client, new_run, make_screen):
    run_id = new_run(1)
    run_start(client, run_id, "APP-5001")
    screen(client, "APP-5001", make_screen("approve"))
    assert run_start(client, run_id, "APP-5002").status_code == 200


def test_a_carry_on_is_not_refused_by_its_own_count(client, new_run):
    run_id = new_run(1)
    run_start(client, run_id, "APP-5001")
    assert carry_on(client, run_id, "APP-5001").status_code == 200
    again = carry_on(client, run_id, "APP-5001")
    assert again.status_code == 200
    steps = client.get("/api/applications/APP-5001/steps").json()
    assert [s["kind"] for s in steps] == ["start"]


def test_a_parked_application_frees_its_slot_until_it_is_carried_on(client, new_run):
    run_id = new_run(1)
    run_start(client, run_id, "APP-5001")
    assert park(client, run_id, "APP-5001").status_code == 200
    assert status_of(client, "APP-5001") == "in_progress"
    assert run_start(client, run_id, "APP-5002").status_code == 200
    refused = carry_on(client, run_id, "APP-5001")
    assert refused.status_code == 409
    client.post("/api/applications/APP-5002/fail", json={"error": "boom"})
    assert carry_on(client, run_id, "APP-5001").status_code == 200
    assert run_start(client, run_id, "APP-5003").status_code == 409


def test_a_failed_attempt_and_a_screen_clear_the_parked_flag(
    client, new_run, make_screen
):
    run_id = new_run(1)
    run_start(client, run_id, "APP-5001")
    park(client, run_id, "APP-5001")
    client.post("/api/applications/APP-5001/fail", json={"error": "boom"})
    with db.reader() as conn:
        row = db.one_row(
            conn, "SELECT parked FROM applications WHERE application_id = 'APP-5001'"
        )
    assert row is not None
    assert row["parked"] == 0
    run_start(client, run_id, "APP-5001")
    park(client, run_id, "APP-5001")
    screen(client, "APP-5001", make_screen("approve"))
    with db.reader() as conn:
        row = db.one_row(
            conn, "SELECT parked FROM applications WHERE application_id = 'APP-5001'"
        )
    assert row is not None
    assert row["parked"] == 0


def test_parking_needs_an_in_progress_application_of_the_run(client, new_run):
    run_id = new_run(2)
    assert park(client, run_id, "APP-5001").status_code == 409
    run_start(client, run_id, "APP-5001")
    client.post("/api/runs/stop-running")
    second = new_run(2)
    assert park(client, second, "APP-5001").status_code == 409


def test_carry_on_moves_an_application_from_a_stopped_run_with_a_step(client, new_run):
    old = new_run(2)
    run_start(client, old, "APP-5001")
    park(client, old, "APP-5001")
    client.post("/api/runs/stop-running")
    new = new_run(2)
    body = carry_on(client, new, "APP-5001").json()
    assert (body["run_id"], body["status"], body["attempts"]) == (
        new,
        "in_progress",
        0,
    )
    steps = client.get("/api/applications/APP-5001/steps").json()
    assert [s["kind"] for s in steps] == ["start", "parked", "carry_on"]
    assert run_start(client, new, "APP-5002").status_code == 200
    assert run_start(client, new, "APP-5003").status_code == 409


def test_carry_on_obeys_the_same_limit_as_a_start(client, new_run):
    old = new_run(2)
    run_start(client, old, "APP-5001")
    client.post("/api/runs/stop-running")
    new = new_run(1)
    run_start(client, new, "APP-5002")
    refused = carry_on(client, new, "APP-5001")
    assert refused.status_code == 409
    assert client.get("/api/applications/APP-5001").json()["run_id"] == old


def test_carry_on_refuses_a_waiting_application_and_one_screened_alone(client, new_run):
    run_id = new_run(3)
    assert carry_on(client, run_id, "APP-5001").status_code == 409
    client.post("/api/applications/APP-5002/start", json={"thread_id": "alone"})
    refused = carry_on(client, run_id, "APP-5002")
    assert refused.status_code == 409
    assert client.get("/api/applications/APP-5002").json()["run_id"] is None


def test_the_work_lists_in_progress_then_waiting_oldest_first(client, new_run):
    old = new_run(3)
    run_start(client, old, "APP-5003")
    run_start(client, old, "APP-5002")
    client.post("/api/applications/APP-5001/start", json={"thread_id": "alone"})
    client.post("/api/runs/stop-running")
    new = new_run(3)
    ids = work(client, new)
    assert ids[:2] == ["APP-5002", "APP-5003"]
    assert ids[2:] == [f"APP-50{n:02d}" for n in range(4, 26)]
    assert "APP-5001" not in ids
    assert len(ids) == 24


def test_the_work_leaves_out_an_evaluations_applications(client, new_run):
    evaluation = new_run(2, kind="evaluation")
    copy = "E1-APP-5001"
    assert run_start(client, evaluation, copy).status_code == 200
    client.post("/api/runs/stop-running")
    ids = work(client, new_run(2))
    assert copy not in ids
    assert len(ids) == 25


def test_the_work_leaves_out_applications_waiting_for_a_sign_off(
    client, new_run, make_screen
):
    old = new_run(2)
    run_start(client, old, "APP-5001")
    screen(client, "APP-5001", make_screen("reject"))
    client.post("/api/runs/stop-running")
    assert status_of(client, "APP-5001") == "waiting_for_sign_off"
    assert "APP-5001" not in work(client, new_run(2))


def test_finish_writes_the_summary_from_the_records(client, new_run, make_screen):
    run_id = new_run(6)
    for application_id in ("APP-5001", "APP-5002", "APP-5003", "APP-5004"):
        run_start(client, run_id, application_id)
    screen(client, "APP-5001", make_screen("approve"))
    screen(client, "APP-5002", make_screen("reject"))
    screen(client, "APP-5003", make_screen("hold"))
    client.post("/api/applications/APP-5001/release")
    run_start(client, run_id, "APP-5005")
    for thread in ("a", "b"):
        client.post("/api/applications/APP-5006/start", json={"thread_id": thread})
        client.post("/api/applications/APP-5006/fail", json={"error": "boom"})
    for _ in range(2):
        run_start(client, run_id, "APP-5007")
        client.post("/api/applications/APP-5007/fail", json={"error": "boom"})
    client.post("/api/applications/APP-5008/start", json={"thread_id": "other"})
    done = finish(client, run_id, 2).json()
    assert done["summary"] == (
        "Approved 1, rejected 1, held 1. "
        "Waiting for a sign-off: APP-5002. "
        "Left for a recruiter: APP-5007. "
        "Still in progress: APP-5004, APP-5005."
    )
    assert status_of(client, "APP-5004") == "in_progress"
    assert status_of(client, "APP-5005") == "in_progress"


def test_a_summary_with_nothing_to_report(client, new_run):
    done = finish(client, new_run()).json()
    assert done["summary"] == "Approved 0, rejected 0, held 0."


def test_a_run_lists_its_applications_with_cost_and_time(client, new_run):
    run_id = new_run(2)
    run_start(client, run_id, "APP-5001")
    run_start(client, run_id, "APP-5002")
    calls = [("APP-5001", 0.25), ("APP-5001", 0.5), ("APP-5002", 1.0)]
    for application_id, cost in calls:
        client.post(
            "/api/model-calls",
            json={
                "application_id": application_id,
                "run_id": run_id,
                "input_tokens": 1,
                "output_tokens": 1,
                "cost": cost,
                "seconds": 1,
            },
        )
    spans = [
        ("APP-5001", "2026-12-16T10:00:00+00:00", "2026-12-16T10:00:10+00:00"),
        ("APP-5001", "2026-12-16T10:05:00+00:00", "2026-12-16T10:05:05+00:00"),
        ("APP-5002", "2026-12-16T10:00:02+00:00", "2026-12-16T10:00:20+00:00"),
    ]
    for application_id, started, finished in spans:
        client.post(
            "/api/work",
            json={
                "application_id": application_id,
                "run_id": run_id,
                "started_at": started,
                "finished_at": finished,
            },
        )
    run = client.get(f"/api/runs/{run_id}").json()
    rows = {a["application_id"]: a for a in run["applications"]}
    assert list(rows) == ["APP-5001", "APP-5002"]
    assert (rows["APP-5001"]["cost"], rows["APP-5001"]["seconds"]) == (0.75, 15)
    assert (rows["APP-5002"]["cost"], rows["APP-5002"]["seconds"]) == (1.0, 18)
    assert rows["APP-5001"]["status"] == "in_progress"
    assert (run["cost"], run["seconds"]) == (1.75, 305)


def test_waits_for_the_write_lock_are_counted(client):
    before = client.get("/api/stats/waits").json()
    client.get("/api/health")
    client.post("/api/applications/APP-5001/start", json={"thread_id": "t"})
    after = client.get("/api/stats/waits").json()
    assert after["count"] == before["count"] + 1
    assert after["total_ms"] >= before["total_ms"]
    assert after["longest_ms"] >= 0


def test_both_engines_wait_300_seconds_for_a_connection(tmp_path):
    url = "postgresql://user:pw@pooler.example/postgres"
    assert db.postgres_engine(url).pool.timeout() == 300  # type: ignore[attr-defined]
    assert db.sqlite_engine(str(tmp_path / "x.db")).pool.timeout() == 300  # type: ignore[attr-defined]


def test_a_write_waits_for_a_held_connection_and_the_wait_is_reported(
    client, monkeypatch
):
    monkeypatch.setattr(db, "POOL_SIZE", 1)
    monkeypatch.setattr(db, "POOL_TIMEOUT", 5)
    db.connect()
    held = threading.Event()

    def hold():
        with db.connection():
            held.set()
            time.sleep(1.2)

    slow = threading.Thread(target=hold)
    slow.start()
    held.wait()
    reply = client.post("/api/applications/APP-5001/start", json={"thread_id": "t"})
    slow.join()
    assert reply.status_code == 200
    assert client.get("/api/stats/waits").json()["longest_ms"] >= 1000
