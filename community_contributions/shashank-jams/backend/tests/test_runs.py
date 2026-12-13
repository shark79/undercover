from concurrent.futures import ThreadPoolExecutor


def start_run(client, cap=5):
    return client.post("/api/runs", json={"cap": cap})


def todos(*pairs):
    return {"todos": [{"application_id": a, "state": s} for a, s in pairs]}


def test_a_run_from_start_to_finish(client):
    assert client.get("/api/runs/latest").json() is None
    run = start_run(client).json()
    assert run["cap"] == 5
    assert run["finished_at"] is None
    assert run["todos"] == []
    path = f"/api/runs/{run['run_id']}"
    plan = todos(("APP-5001", "to_do"), ("APP-5002", "in_progress"))
    updated = client.put(f"{path}/todos", json=plan).json()
    assert updated["todos"] == plan["todos"]
    assert client.get("/api/runs/latest").json() == updated
    done = client.post(f"{path}/finish", json={"summary": "Screened 2."}).json()
    assert done["summary"] == "Screened 2."
    assert done["finished_at"]
    assert client.get("/api/runs/latest").json() == done


def test_run_rules(client):
    assert start_run(client, 0).status_code == 422
    run = start_run(client).json()
    path = f"/api/runs/{run['run_id']}"
    assert start_run(client).status_code == 409
    bad = {"todos": [{"application_id": "APP-5001", "state": "skipped"}]}
    assert client.put(f"{path}/todos", json=bad).status_code == 422
    assert client.post(f"{path}/finish", json={"summary": ""}).status_code == 422
    client.post(f"{path}/finish", json={"summary": "Done."})
    plan = todos(("APP-5001", "done"))
    assert client.put(f"{path}/todos", json=plan).status_code == 409
    assert client.post(f"{path}/finish", json={"summary": "Again"}).status_code == 409
    assert start_run(client).status_code == 200


def test_an_unknown_run_is_404(client):
    assert client.put("/api/runs/nope/todos", json=todos()).status_code == 404
    assert (
        client.post("/api/runs/nope/finish", json={"summary": "x"}).status_code == 404
    )


def run_start(client, run_id, application_id):
    return client.post(
        f"/api/runs/{run_id}/applications/{application_id}/start",
        json={"thread_id": "t1"},
    )


def status_of(client, application_id):
    return client.get(f"/api/applications/{application_id}").json()["status"]


def test_a_run_screens_one_application_at_a_time(client):
    run_id = start_run(client).json()["run_id"]
    assert run_start(client, run_id, "APP-5001").json()["status"] == "in_progress"
    second = run_start(client, run_id, "APP-5002")
    assert second.status_code == 409
    assert second.json()["detail"] == (
        "APP-5001 is being screened; screen one application at a time"
    )
    assert run_start(client, run_id, "APP-5001").status_code == 409


def test_two_parallel_starts_let_only_one_through(client):
    run_id = start_run(client).json()["run_id"]
    with ThreadPoolExecutor(2) as pool:
        codes = list(
            pool.map(
                lambda a: run_start(client, run_id, a).status_code,
                ["APP-5001", "APP-5002"],
            )
        )
    assert sorted(codes) == [200, 409]


def test_start_in_a_run_checks_the_run_and_the_application(client):
    assert run_start(client, "nope", "APP-5001").status_code == 404
    run_id = start_run(client).json()["run_id"]
    assert run_start(client, run_id, "APP-0000").status_code == 404
    client.post(f"/api/runs/{run_id}/finish", json={"summary": "Done."})
    assert run_start(client, run_id, "APP-5001").status_code == 409


def test_a_run_is_capped_but_may_retry(client):
    run_id = start_run(client, 1).json()["run_id"]
    run_start(client, run_id, "APP-5001")
    client.post("/api/applications/APP-5001/fail", json={"error": "boom"})
    refused = run_start(client, run_id, "APP-5002")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "This run is capped at 1 applications"
    assert run_start(client, run_id, "APP-5001").status_code == 200
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["started"] == ["APP-5001"]


def test_to_screen_is_retries_then_new_up_to_the_cap(client):
    run_id = start_run(client, 3).json()["run_id"]
    assert client.get(f"/api/runs/{run_id}").json()["to_screen"] == [
        "APP-5001",
        "APP-5002",
        "APP-5003",
    ]
    run_start(client, run_id, "APP-5002")
    client.post("/api/applications/APP-5002/fail", json={"error": "boom"})
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["started"] == ["APP-5002"]
    assert run["to_screen"] == ["APP-5002", "APP-5001", "APP-5003"]


def test_get_run_of_an_unknown_run_is_404(client):
    assert client.get("/api/runs/nope").status_code == 404


def test_finish_fails_only_this_runs_in_progress_application(client):
    run_id = start_run(client).json()["run_id"]
    run_start(client, run_id, "APP-5001")
    client.post("/api/applications/APP-5002/start", json={"thread_id": "alone"})
    client.post(f"/api/runs/{run_id}/finish", json={"summary": "Stopped."})
    assert status_of(client, "APP-5001") == "waiting"
    steps = client.get("/api/applications/APP-5001/steps").json()
    assert steps[-1]["detail"] == "The run stopped before this application was finished"
    assert status_of(client, "APP-5002") == "in_progress"


def test_update_todos_refusals(client):
    run_id = start_run(client, 1).json()["run_id"]
    path = f"/api/runs/{run_id}/todos"
    over = client.put(path, json=todos(("APP-5001", "to_do"), ("APP-5002", "to_do")))
    assert over.status_code == 422
    assert over.json()["detail"] == (
        "The list has more applications than the run's cap of 1"
    )
    unknown = client.put(path, json=todos(("APP-0000", "to_do")))
    assert unknown.status_code == 422
    assert unknown.json()["detail"] == "No application APP-0000"
    left = client.put(path, json=todos(("APP-5001", "left_for_recruiter")))
    assert left.status_code == 422
    assert left.json()["detail"] == (
        "APP-5001 has not failed 2 times, so is not left for a recruiter"
    )
    assert client.put(path, json=todos(("APP-5001", "done"))).status_code == 200


def test_a_start_alone_and_a_start_in_a_run_never_both_win(client):
    ids = [f"APP-50{n:02d}" for n in range(1, 11)]
    for application_id in ids:
        run_id = start_run(client).json()["run_id"]
        with ThreadPoolExecutor(2) as pool:
            alone = pool.submit(
                client.post,
                f"/api/applications/{application_id}/start",
                json={"thread_id": "alone"},
            )
            in_run = pool.submit(run_start, client, run_id, application_id)
            codes = [alone.result().status_code, in_run.result().status_code]
        assert sorted(codes) == [200, 409]
        client.post(f"/api/runs/{run_id}/finish", json={"summary": "Done."})
        expected = "in_progress" if codes[0] == 200 else "waiting"
        assert status_of(client, application_id) == expected


def test_update_todos_accepts_an_application_that_failed_twice(client):
    run_id = start_run(client, 1).json()["run_id"]
    for thread in ("a", "b"):
        client.post("/api/applications/APP-5001/start", json={"thread_id": thread})
        client.post("/api/applications/APP-5001/fail", json={"error": "boom"})
    reply = client.put(
        f"/api/runs/{run_id}/todos", json=todos(("APP-5001", "left_for_recruiter"))
    )
    assert reply.status_code == 200
    assert reply.json()["todos"] == [
        {"application_id": "APP-5001", "state": "left_for_recruiter"}
    ]
