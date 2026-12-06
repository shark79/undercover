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
