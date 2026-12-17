import json

import httpx
import pytest

from agent import api


def serve(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        api, "backend", lambda: httpx.Client(transport=transport, base_url="http://t")
    )


def test_a_good_reply_comes_back_as_data(monkeypatch):
    serve(monkeypatch, lambda request: httpx.Response(200, json={"a": 1}))
    assert api.call("GET", "/x") == {"a": 1}


def test_a_refusal_carries_the_status_and_the_detail(monkeypatch):
    serve(monkeypatch, lambda r: httpx.Response(409, json={"detail": "Run is over"}))
    with pytest.raises(api.Refused) as raised:
        api.call("POST", "/x")
    assert (raised.value.status, raised.value.detail) == (409, "Run is over")
    assert str(raised.value) == "Refused (409): Run is over"


def test_an_error_body_that_is_not_json_is_refused_with_its_text(monkeypatch):
    serve(monkeypatch, lambda r: httpx.Response(502, text="Bad Gateway"))
    with pytest.raises(api.Refused, match=r"Refused \(502\): Bad Gateway"):
        api.call("GET", "/x")


def test_a_json_error_body_with_no_detail_is_refused_with_its_text(monkeypatch):
    serve(monkeypatch, lambda r: httpx.Response(500, json={"oops": 1}))
    with pytest.raises(api.Refused) as raised:
        api.call("GET", "/x")
    assert raised.value.detail == '{"oops":1}'


def test_waiting_applications_is_the_one_waiting_filter(monkeypatch):
    queue = [
        {"application_id": "A", "status": "waiting"},
        {"application_id": "B", "status": "in_progress"},
    ]
    serve(monkeypatch, lambda r: httpx.Response(200, json=queue))
    assert api.waiting_applications() == [queue[0]]


def test_the_client_waits_300_seconds_not_30():
    assert api.backend().timeout == httpx.Timeout(300)


@pytest.mark.parametrize(
    ("call", "method", "path"),
    [
        (lambda: api.get_run_work("r1"), "GET", "/api/runs/r1/work"),
        (api.stop_running_runs, "POST", "/api/runs/stop-running"),
        (
            lambda: api.carry_on_in_run("r1", "APP-1"),
            "POST",
            "/api/runs/r1/applications/APP-1/carry-on",
        ),
        (
            lambda: api.park_screening("r1", "APP-1"),
            "POST",
            "/api/runs/r1/applications/APP-1/park",
        ),
        (lambda: api.finish_run("r1", 4), "POST", "/api/runs/r1/finish"),
        (lambda: api.start_run("dispatch", 3, "m", "low"), "POST", "/api/runs"),
    ],
)
def test_the_run_operations_call_their_backend_paths(monkeypatch, call, method, path):
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.content))
        return httpx.Response(200, json=[])

    serve(monkeypatch, handler)
    call()
    assert seen[0][:2] == (method, path)


def test_start_run_sends_every_input_for_a_dispatch_and_an_evaluation(monkeypatch):
    bodies = []
    serve(
        monkeypatch,
        lambda r: bodies.append(r.content) or httpx.Response(200, json={}),
    )
    api.start_run("dispatch", 3, "openai/gpt-6-luna", "low")
    api.start_run("evaluation", 5, "m", "none", ("held_out", True))
    assert json.loads(bodies[0]) == {
        "kind": "dispatch",
        "at_once": 3,
        "set": None,
        "tiny": None,
        "model": "openai/gpt-6-luna",
        "effort": "low",
    }
    assert json.loads(bodies[1]) == {
        "kind": "evaluation",
        "at_once": 5,
        "set": "held_out",
        "tiny": True,
        "model": "m",
        "effort": "none",
    }
