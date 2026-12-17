"""Evaluations: copies of a labelled set, kept out of the queue and scored."""

import json

import pytest

from backend import db

TINY = ["APP-5001", "APP-5009", "APP-5014", "APP-5018", "APP-5024"]
KNOCKOUTS = {"K1": "pass", "K2": "pass", "K3": "pass", "K4": "pass"}
KEY_FIELDS = ("reason", "tests", "difficulty", "case", "pair_id", "failure_class")


def start_evaluation(client, set="evaluation", tiny=True, at_once=5):
    body = {
        "kind": "evaluation",
        "at_once": at_once,
        "set": set,
        "tiny": tiny,
        "model": "test-model",
        "effort": "low",
    }
    return client.post("/api/runs", json=body)


def queue(client):
    return client.get("/api/applications").json()


def rows(sql):
    with db.reader() as conn:
        return db.all_rows(conn, sql)


def answer(decision, **over):
    """A hand-built answer key record: every knock-out passes, C1 and C3 at 4."""
    record = {
        "decision": decision,
        "knockouts": KNOCKOUTS,
        "critical": {"C1": 4, "C3": 4},
        "score_band": "60-79",
    }
    return {**record, **over}


def stored_screen(decision, score=70.0):
    ratings = {f"C{i}": {"rating": 4, "evidence": "x"} for i in range(1, 9)}
    return {
        "knockouts": KNOCKOUTS,
        "ratings": ratings,
        "hold_reasons": [],
        "decision": decision,
        "reference": ["C1"],
        "rationale": "Because.",
        "score": score,
        "requires_sign_off": decision == "reject",
    }


def put_answer(original, record):
    with db.connection() as conn:
        db.write(
            conn,
            "UPDATE answers SET record = :record WHERE application_id = :id",
            record=json.dumps(record),
            id=original,
        )


def put_screen(copy_id, decision, score=70.0):
    with db.connection() as conn:
        db.write(
            conn,
            "INSERT INTO screens (application_id, record, created_at)"
            " VALUES (:id, :record, 'now')",
            id=copy_id,
            record=json.dumps(stored_screen(decision, score)),
        )


def call(client, copy_id, run_id, cost, seconds=1.0):
    body = {
        "application_id": copy_id,
        "run_id": run_id,
        "input_tokens": 10,
        "output_tokens": 5,
        "cost": cost,
        "seconds": seconds,
    }
    assert client.post("/api/model-calls", json=body).status_code == 200


def span(client, copy_id, run_id, start, end):
    body = {
        "application_id": copy_id,
        "run_id": run_id,
        "started_at": f"2026-01-01T10:{start}+00:00",
        "finished_at": f"2026-01-01T10:{end}+00:00",
    }
    assert client.post("/api/work", json=body).status_code == 200


def test_seeding_stores_both_labelled_sets_and_their_keys(client):
    sets = rows(
        "SELECT set_name, COUNT(*) AS n, SUM(tiny) AS tiny"
        " FROM labelled_applications GROUP BY set_name ORDER BY set_name"
    )
    assert [(r["set_name"], r["n"], r["tiny"]) for r in sets] == [
        ("evaluation", 25, 5),
        ("held_out", 25, 5),
    ]
    keys = rows("SELECT set_name, COUNT(*) AS n FROM answers GROUP BY set_name")
    assert {r["set_name"]: r["n"] for r in keys} == {"evaluation": 25, "held_out": 25}
    assert len(queue(client)) == 25


def test_a_tiny_evaluation_copies_five_applications_and_the_queue_is_untouched(client):
    before = queue(client)
    run = start_evaluation(client).json()
    assert run["kind"] == "evaluation"
    ids = [a["application_id"] for a in run["applications"]]
    assert ids == [f"E{run['number']}-{i}" for i in TINY]
    assert queue(client) == before
    copy = client.get(f"/api/applications/{ids[0]}").json()
    assert copy["copy_of"] == "APP-5001"
    assert copy["status"] == "waiting"
    assert (
        "E1-APP-5001"
        in rows("SELECT record FROM applications WHERE copy_of IS NOT NULL LIMIT 1")[0][
            "record"
        ]
    )
    assert client.get("/api/applications/APP-5001").json()["copy_of"] is None


def test_a_tiny_evaluation_never_reads_the_answers(client):
    with db.connection() as conn:
        db.write(conn, "DELETE FROM answers")
    assert len(start_evaluation(client, tiny=True).json()["applications"]) == 5


def test_the_held_out_set_is_copied_from_its_own_labelled_applications(client):
    run = start_evaluation(client, set="held_out", tiny=True).json()
    ids = [a["application_id"] for a in run["applications"]]
    assert len(ids) == 5
    assert all(i.startswith(f"E{run['number']}-APP-51") for i in ids)
    assert len(queue(client)) == 25


def test_the_whole_set_copies_all_twenty_five(client):
    run = start_evaluation(client, tiny=False).json()
    assert len(run["applications"]) == 25


def test_an_evaluation_needs_a_set_and_a_dispatch_has_none(client, new_run):
    assert start_evaluation(client, set="nope").status_code == 422
    body = {
        "kind": "evaluation",
        "at_once": 1,
        "set": None,
        "tiny": None,
        "model": "m",
        "effort": "low",
    }
    assert client.post("/api/runs", json=body).status_code == 422
    body = {**body, "kind": "dispatch", "set": "evaluation"}
    assert client.post("/api/runs", json=body).status_code == 422


def test_a_copy_holds_nothing_from_the_answer_key(client):
    run = start_evaluation(client).json()
    copy_id = run["applications"][0]["application_id"]
    for path in (f"/api/applications/{copy_id}", "/api/applications"):
        text = client.get(path).text
        for record in rows("SELECT record FROM answers"):
            key = json.loads(record["record"])
            assert key["reason"] not in text
            assert key["tests"] not in text
    fields = set(client.get(f"/api/applications/{copy_id}").json())
    assert not fields & set(KEY_FIELDS)


def test_a_copy_cannot_be_signed_off(client, make_screen):
    run = start_evaluation(client).json()
    copy_id = run["applications"][0]["application_id"]
    client.post(
        f"/api/runs/{run['run_id']}/applications/{copy_id}/start",
        json={"thread_id": "t"},
    )
    put_screen(copy_id, "reject")
    with db.connection() as conn:
        db.write(
            conn,
            "UPDATE applications SET status = 'waiting_for_sign_off'"
            " WHERE application_id = :id",
            id=copy_id,
        )
    refused = client.post(
        f"/api/applications/{copy_id}/sign-off", json={"recruiter_id": "REC-01"}
    )
    assert refused.status_code == 409
    assert "copy" in refused.json()["detail"]
    assert rows("SELECT * FROM sign_offs") == []


def test_an_evaluations_work_is_its_own_copies_and_a_dispatch_never_lists_copies(
    client, new_run
):
    run = start_evaluation(client).json()
    own = client.get(f"/api/runs/{run['run_id']}/work").json()
    assert own == [a["application_id"] for a in run["applications"]]
    client.post("/api/runs/stop-running")
    dispatch = client.get(f"/api/runs/{new_run(3)}/work").json()
    assert dispatch == [f"APP-50{n:02d}" for n in range(1, 26)]


def test_a_stopped_evaluation_shows_stopped_and_the_next_one_leaves_it_alone(client):
    first = start_evaluation(client).json()
    copy_id = first["applications"][0]["application_id"]
    client.post(
        f"/api/runs/{first['run_id']}/applications/{copy_id}/start",
        json={"thread_id": "t"},
    )
    client.post("/api/runs/stop-running")
    assert client.get(f"/api/runs/{first['run_id']}").json()["status"] == "stopped"
    second = start_evaluation(client).json()
    work = client.get(f"/api/runs/{second['run_id']}/work").json()
    assert copy_id not in work
    assert len(work) == 5


def hand_built(client):
    """Five copies with one of each mistake, one undecided, and set times and costs."""
    run = start_evaluation(client).json()
    copies = [a["application_id"] for a in run["applications"]]
    recruiters = ["approve", "approve", "reject", "approve", "hold"]
    for original, decision in zip(TINY, recruiters, strict=True):
        put_answer(original, answer(decision))
    for copy_id, decision in zip(
        copies, ["approve", "reject", "approve", "hold"], strict=False
    ):
        put_screen(copy_id, decision)
    return run["run_id"], copies


def test_the_measures_match_a_hand_built_evaluation(client):
    run_id, copies = hand_built(client)
    for copy_id, cost in zip(copies, [0.010, 0.020, 0.030, 0.040, 0.050], strict=True):
        call(client, copy_id, run_id, cost)
    call(client, copies[0], run_id, 0.005)
    span(client, copies[0], run_id, "00:00", "00:20")
    span(client, copies[1], run_id, "00:05", "00:35")
    span(client, copies[2], run_id, "00:10", "01:00")
    span(client, copies[3], run_id, "00:00", "00:10")
    span(client, copies[3], run_id, "00:30", "00:40")
    span(client, copies[4], run_id, "00:20", "00:40")
    client.post("/api/runs/stop-running")
    measures = client.get(f"/api/evaluations/{run_id}").json()["measures"]
    assert measures["decision_accuracy"] == pytest.approx(2 / 5)
    assert measures["accuracy"] == pytest.approx(1 / 5)
    assert measures["mistake_cost"] == 2000 + 150 + 40
    assert measures["straight_through"] == pytest.approx(3 / 5)
    assert measures["cost"] == pytest.approx(0.155)
    assert measures["cost_per_application"] == pytest.approx(0.031)
    assert measures["seconds"] == 60
    assert measures["slowest"] == 50
    assert measures["seconds_per_application"] == pytest.approx(28)


def test_each_application_row_sets_the_recruiter_beside_the_agent(client):
    run_id, copies = hand_built(client)
    detail = client.get(f"/api/evaluations/{run_id}").json()
    by_id = {r["application_id"]: r for r in detail["rows"]}
    wrong = by_id[copies[1]]
    assert (wrong["recruiter_decision"], wrong["agent_decision"]) == (
        "approve",
        "reject",
    )
    assert wrong["mistake_cost"] == 2000
    assert "decision" in wrong["misses"]
    assert by_id[copies[0]]["misses"] == []
    assert by_id[copies[4]]["agent_decision"] is None
    assert by_id[copies[4]]["misses"] == ["no screen"]
    assert by_id[copies[4]]["recruiter_decision"] == "hold"
    assert by_id[copies[0]]["original_id"] == "APP-5001"


def test_counts_of_failed_parked_forced_and_checked_screens(client):
    run = start_evaluation(client).json()
    run_id = run["run_id"]
    c = [a["application_id"] for a in run["applications"]]

    def start(copy_id):
        return client.post(
            f"/api/runs/{run_id}/applications/{copy_id}/start",
            json={"thread_id": "t"},
        )

    def submitted(copy_id, *routes):
        for route in routes:
            step = {"kind": "tool_call", "detail": f"submit_screen ({route}) {{}}"}
            client.post(f"/api/applications/{copy_id}/steps", json=step)

    for _ in range(2):
        start(c[0])
        submitted(c[0], "forced")
        client.post(f"/api/applications/{c[0]}/fail", json={"error": "boom"})
    start(c[1])
    client.post(f"/api/runs/{run_id}/applications/{c[1]}/park")
    submitted(c[2], "checked", "checked")
    submitted(c[3], "checked", "forced")
    submitted(c[4], "checked")
    client.post(
        f"/api/applications/{c[3]}/steps",
        json={"kind": "tool_call", "detail": "read_sections {}"},
    )
    for copy_id in c[2:]:
        put_screen(copy_id, "approve")
    measures = client.get(f"/api/evaluations/{run_id}").json()["measures"]
    assert (measures["failed_attempts"], measures["parked"]) == (2, 1)
    # Screens, not calls, and the last call of each copy: c[0] never screened, c[3]
    # was refused once as checked before its accepted, forced screen.
    assert (measures["forced"], measures["checked"]) == (1, 2)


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


def submit(client, copy_id, screen):
    client.post(f"/api/applications/{copy_id}/months", json={"roles": ROLES})
    return client.post(f"/api/applications/{copy_id}/screen", json=screen)


def test_a_copy_of_a_running_evaluation_is_screened_and_the_same_screen_repeats(
    client, make_screen
):
    run = start_evaluation(client).json()
    copy_id = run["applications"][0]["application_id"]
    copy_start(client, run["run_id"], copy_id)
    screen = make_screen("approve")
    assert submit(client, copy_id, screen).status_code == 200
    assert submit(client, copy_id, screen).status_code == 200


def test_a_copy_of_a_stopped_evaluation_gets_no_screen(client, make_screen):
    run = start_evaluation(client).json()
    copy_id = run["applications"][0]["application_id"]
    copy_start(client, run["run_id"], copy_id)
    client.post("/api/runs/stop-running")
    refused = submit(client, copy_id, make_screen("approve"))
    assert refused.status_code == 409
    assert "stopped" in refused.json()["detail"]
    assert rows("SELECT * FROM screens") == []


def other_run(client):
    """A second evaluation, started once the first is stopped."""
    client.post("/api/runs/stop-running")
    return start_evaluation(client).json()


def copy_start(client, run_id, copy_id, thread="t"):
    return client.post(
        f"/api/runs/{run_id}/applications/{copy_id}/start", json={"thread_id": thread}
    )


def test_a_copy_cannot_be_screened_alone(client):
    copy_id = start_evaluation(client).json()["applications"][0]["application_id"]
    refused = client.post(
        f"/api/applications/{copy_id}/start", json={"thread_id": "alone"}
    )
    assert refused.status_code == 409
    assert "copy" in refused.json()["detail"]


def test_a_copy_cannot_start_in_a_dispatch_or_another_evaluation(client, new_run):
    first = start_evaluation(client).json()
    copy_id = first["applications"][0]["application_id"]
    second = other_run(client)
    assert copy_start(client, second["run_id"], copy_id).status_code == 409
    client.post("/api/runs/stop-running")
    assert copy_start(client, new_run(3), copy_id).status_code == 409
    assert client.get(f"/api/applications/{copy_id}").json()["status"] == "waiting"


def test_a_queue_application_cannot_start_in_an_evaluation(client):
    run = start_evaluation(client).json()
    refused = copy_start(client, run["run_id"], "APP-5002")
    assert refused.status_code == 409
    assert client.get("/api/applications/APP-5002").json()["status"] == "waiting"


def test_a_copy_started_in_its_own_evaluation_still_runs(client):
    run = start_evaluation(client).json()
    started = copy_start(
        client, run["run_id"], run["applications"][0]["application_id"]
    )
    assert started.json()["status"] == "in_progress"


def test_a_copy_cannot_be_carried_on_in_a_dispatch_or_another_evaluation(
    client, new_run
):
    first = start_evaluation(client).json()
    copy_id = first["applications"][0]["application_id"]
    copy_start(client, first["run_id"], copy_id)
    second = other_run(client)
    carry = f"/api/runs/{second['run_id']}/applications/{copy_id}/carry-on"
    assert client.post(carry).status_code == 409
    client.post("/api/runs/stop-running")
    dispatch = new_run(3)
    assert (
        client.post(f"/api/runs/{dispatch}/applications/{copy_id}/carry-on").status_code
        == 409
    )
    row = client.get(f"/api/applications/{copy_id}").json()
    assert row["run_id"] == first["run_id"]


def test_a_queue_application_cannot_be_carried_on_into_an_evaluation(client, new_run):
    old = new_run(2)
    client.post(f"/api/runs/{old}/applications/APP-5002/start", json={"thread_id": "t"})
    client.post("/api/runs/stop-running")
    run = start_evaluation(client).json()
    carry = f"/api/runs/{run['run_id']}/applications/APP-5002/carry-on"
    refused = client.post(carry)
    assert refused.status_code == 409
    assert client.get("/api/applications/APP-5002").json()["run_id"] == old


def test_the_list_is_newest_first_and_dispatches_are_left_out(client, new_run):
    dispatch = new_run(1)
    client.post(f"/api/runs/{dispatch}/finish", json={"client_retries": 0})
    first = start_evaluation(client).json()
    client.post("/api/runs/stop-running")
    second = start_evaluation(client, set="held_out").json()
    listed = client.get("/api/evaluations").json()
    assert [e["run_id"] for e in listed] == [second["run_id"], first["run_id"]]
    assert listed[0]["set"] == "held_out"
    assert "measures" in listed[0]
    assert client.get(f"/api/evaluations/{dispatch}").status_code == 404
    assert client.get("/api/evaluations/nope").status_code == 404


def test_item_scores_are_numbers_with_no_field_of_the_key(client):
    run_id, copies = hand_built(client)
    call(client, copies[1], run_id, 0.02, 1.0)
    scores = client.get(f"/api/evaluations/{run_id}/item_scores").json()
    assert set(scores) == {"measures", "items"}
    item = next(i for i in scores["items"] if i["copy_id"] == copies[1])
    assert set(item) == {
        "application_id",
        "copy_id",
        "decision_correct",
        "correct",
        "mistake_cost",
        "llm_cost",
        "seconds",
    }
    assert item["application_id"] == "APP-5009"
    assert (item["decision_correct"], item["correct"], item["mistake_cost"]) == (
        0,
        0,
        2000,
    )
    assert item["llm_cost"] == pytest.approx(0.02)
    text = json.dumps(scores)
    assert "recruiter" not in text
    assert not any(f in text for f in KEY_FIELDS)
