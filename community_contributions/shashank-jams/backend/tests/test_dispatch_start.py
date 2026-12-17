"""Starting a dispatch: the backend asks the agent's service and writes nothing."""

import httpx
import pytest

from backend import agent_service, db

UNREACHABLE = "The agent's service isn't running"


def reply(status, body):
    return httpx.Response(status, json=body, request=httpx.Request("POST", "http://x"))


def start(client, at_once=3):
    return client.post("/api/dispatches", json={"at_once": at_once})


def tables(client):
    with db.reader() as conn:
        return (
            db.all_rows(conn, "SELECT * FROM runs"),
            db.all_rows(conn, "SELECT application_id, status FROM applications"),
            db.all_rows(conn, "SELECT * FROM steps"),
        )


def test_a_start_with_the_service_down_answers_503_and_writes_nothing(client):
    before = tables(client)
    answer = start(client)
    assert answer.status_code == 503
    assert answer.json() == {"detail": UNREACHABLE}
    assert tables(client) == before


def test_a_start_passes_n_to_the_service_and_writes_nothing_itself(client, monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs["json"]))
        return reply(202, {"at_once": 5})

    monkeypatch.setattr(agent_service.httpx, "post", post)
    before = tables(client)
    answer = start(client, 5)
    assert answer.status_code == 202
    assert answer.json() == {"at_once": 5}
    assert calls == [("http://127.0.0.1:9/api/dispatches", {"at_once": 5})]
    assert tables(client) == before


def test_the_services_409_is_relayed_with_its_message(client, monkeypatch):
    monkeypatch.setattr(
        agent_service.httpx,
        "post",
        lambda *a, **k: reply(409, {"detail": "A dispatch is already running"}),
    )
    answer = start(client)
    assert answer.status_code == 409
    assert answer.json() == {"detail": "A dispatch is already running"}


def test_any_other_failure_of_the_service_answers_502(client, monkeypatch):
    monkeypatch.setattr(
        agent_service.httpx, "post", lambda *a, **k: reply(500, {"detail": "boom"})
    )
    assert start(client).status_code == 502


@pytest.mark.parametrize("at_once", [0, 26, -3])
def test_n_outside_1_to_25_is_refused_before_the_service_is_called(
    client, monkeypatch, at_once
):
    monkeypatch.setattr(
        agent_service.httpx, "post", lambda *a, **k: pytest.fail("called the service")
    )
    answer = start(client, at_once)
    assert answer.status_code == 422
    assert answer.json() == {"detail": "N must be a whole number from 1 to 25."}


def test_a_start_must_give_n(client):
    answer = client.post("/api/dispatches", json={})
    assert answer.status_code == 422
    assert answer.json() == {"detail": "N must be a whole number from 1 to 25."}


def test_other_operations_keep_fastapis_422_detail(client):
    answer = client.post("/api/runs", json={})
    assert answer.status_code == 422
    assert isinstance(answer.json()["detail"], list)
