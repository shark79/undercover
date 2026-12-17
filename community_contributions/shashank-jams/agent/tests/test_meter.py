"""Cost and time by run: the meter on each model call, and a span around each invoke."""

import logging
from contextlib import nullcontext

import pytest
from langchain_core.messages import AIMessage

from agent import api, graph, models, screener, usage
from agent.tests.stubs import (
    CALL_COST,
    FORCED_COST,
    screen_script,
    stub,
    tool_call,
)
from backend import db
from backend.schemas import Screen

APP = "APP-5001"


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    return client


@pytest.fixture
def forcing(monkeypatch):
    listed = {models.DEFAULT_MODEL: ["structured_outputs"]}
    monkeypatch.setattr(models, "openrouter_models", lambda: listed)


def rows(table):
    order = "at" if table == "model_calls" else "started_at"
    with db.reader() as conn:
        return db.all_rows(conn, f"SELECT * FROM {table} ORDER BY {order}")  # noqa: S608


def test_every_model_call_is_recorded_with_its_cost_and_run(
    backend, forcing, make_screen
):
    run_id = backend.post("/api/runs", json={"cap": 1}).json()["run_id"]
    script = screen_script(make_screen())
    llm = stub(*script, forced=[Screen(**make_screen())])
    screener.screen_application(APP, run_id, llm)
    calls = rows("model_calls")
    assert len(calls) == len(script) + 1
    assert {c["run_id"] for c in calls} == {run_id}
    assert {c["application_id"] for c in calls} == {APP}
    costs = sorted(c["cost"] for c in calls)
    assert costs == sorted([CALL_COST] * len(script) + [FORCED_COST])
    assert {(c["input_tokens"], c["output_tokens"]) for c in calls} == {(7, 3)}
    assert all(c["seconds"] >= 0 for c in calls)
    assert {w["run_id"] for w in rows("work")} == {run_id}


def test_a_reply_with_no_cost_records_zero(backend, make_screen):
    screener.screen_application(APP, None, stub(AIMessage(content="Done.")))
    (call,) = rows("model_calls")
    assert (call["cost"], call["input_tokens"], call["output_tokens"]) == (0, 0, 0)


def test_a_reply_whose_usage_is_null_records_zero(backend, make_screen):
    """A server that leaves out usage gives token_usage None; the call still counts."""
    reply = AIMessage(content="Done.", response_metadata={"token_usage": None})
    screener.screen_application(APP, None, stub(reply))
    (call,) = rows("model_calls")
    assert (call["cost"], call["input_tokens"], call["output_tokens"]) == (0, 0, 0)


def test_a_screen_alone_records_with_no_run(backend, make_screen):
    screener.screen_alone(APP, stub(*screen_script(make_screen())))
    assert {c["run_id"] for c in rows("model_calls")} == {None}
    (span,) = rows("work")
    assert span["run_id"] is None


def test_a_node_that_fails_after_a_call_still_records_the_call(
    backend, make_screen, monkeypatch
):
    def fails(*_, **__):
        raise RuntimeError("the forced call blew up")

    monkeypatch.setattr(graph, "force_screen", fails)
    llm = stub(tool_call("get_screening_input"))
    report = screener.screen_application(APP, None, llm)
    assert "the forced call blew up" in report
    (call,) = rows("model_calls")
    assert call["cost"] == CALL_COST
    (span,) = rows("work")
    assert span["application_id"] == APP


def test_a_failing_record_model_call_does_not_stop_the_screen(
    backend, make_screen, monkeypatch, caplog
):
    def down(*_, **__):
        raise api.Refused(500, "backend down")

    monkeypatch.setattr(api, "record_model_call", down)
    with caplog.at_level(logging.WARNING):
        report = screener.screen_application(
            APP, None, stub(*screen_script(make_screen()))
        )
    assert report.startswith(f"{APP}: approve, 60.0")
    assert rows("model_calls") == []
    assert "backend down" in caplog.text


def test_a_failing_record_work_does_not_stop_the_screen(
    backend, make_screen, monkeypatch, caplog
):
    def down(*_, **__):
        raise api.Refused(500, "backend down")

    monkeypatch.setattr(api, "record_work", down)
    with caplog.at_level(logging.WARNING):
        report = screener.screen_application(
            APP, None, stub(*screen_script(make_screen()))
        )
    assert report.startswith(f"{APP}: approve, 60.0")
    assert "backend down" in caplog.text


def test_a_screen_resumed_after_its_pause_records_two_spans(backend, make_screen):
    screener.screen_application(APP, None, stub(*screen_script(make_screen("reject"))))
    (first,) = rows("work")
    sign_off = {"recruiter_id": "REC-01"}
    backend.post(f"/api/applications/{APP}/sign-off", json=sign_off)
    screener.carry_on(APP)
    first, second = rows("work")
    assert first["finished_at"] < second["started_at"]  # the wait is no one's time
    assert first["started_at"] <= first["finished_at"]
    assert second["started_at"] <= second["finished_at"]


def test_the_retry_counter_counts_the_openai_clients_retry_lines():
    log = logging.getLogger("openai._base_client")
    log.setLevel(logging.NOTSET)
    usage.install()
    usage.reset()
    log.info("Retrying request in 0.5 seconds (retry 1 of 5)")
    log.info("Retrying request in 1.0 seconds (retry 2 of 5)")
    log.info("Some other line")
    assert usage.count() == 2
    usage.reset()
    assert usage.count() == 0
