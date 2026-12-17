import pytest

from backend import db

CALL = {
    "application_id": "APP-5001",
    "run_id": None,
    "input_tokens": 10,
    "output_tokens": 5,
    "cost": 0.01,
    "seconds": 1.5,
}
SPAN = {
    "application_id": "APP-5001",
    "run_id": None,
    "started_at": "2026-12-16T10:00:00.000000+00:00",
    "finished_at": "2026-12-16T10:00:03.000000+00:00",
}
OPERATIONS = [("/api/model-calls", CALL, "model_calls"), ("/api/work", SPAN, "work")]


def rows(table):
    with db.reader() as conn:
        return db.all_rows(conn, f"SELECT * FROM {table}")  # noqa: S608


@pytest.mark.parametrize(("path", "body", "table"), OPERATIONS)
def test_a_record_is_stored_with_no_run(client, path, body, table):
    assert client.post(path, json=body).status_code == 200
    (row,) = rows(table)
    assert row["application_id"] == "APP-5001"
    assert row["run_id"] is None


@pytest.mark.parametrize(("path", "body", "table"), OPERATIONS)
def test_a_record_is_stored_with_its_run(client, path, body, table):
    run_id = client.post("/api/runs", json={"cap": 1}).json()["run_id"]
    assert client.post(path, json={**body, "run_id": run_id}).status_code == 200
    assert rows(table)[0]["run_id"] == run_id


@pytest.mark.parametrize(("path", "body", "table"), OPERATIONS)
def test_a_record_without_run_id_is_refused(client, path, body, table):
    without = {k: v for k, v in body.items() if k != "run_id"}
    assert client.post(path, json=without).status_code == 422
    assert rows(table) == []


@pytest.mark.parametrize(("path", "body", "table"), OPERATIONS)
def test_an_unknown_application_or_run_is_refused(client, path, body, table):
    assert (
        client.post(path, json={**body, "application_id": "APP-1"}).status_code == 404
    )
    assert client.post(path, json={**body, "run_id": "nope"}).status_code == 404
    assert rows(table) == []


def test_a_model_call_returns_what_was_stored(client):
    stored = client.post("/api/model-calls", json=CALL).json()
    assert stored["cost"] == 0.01
    assert stored["at"]
