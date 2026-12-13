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
