"""Carrying on: what a new run, a solo carry-on and the agent's service pick back up."""

import logging
from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, checkpoints, graph, main, screener, service
from agent.tests.stubs import FailingModel, counting, screen_script, stub, tool_call

APP = "APP-5001"


class Down(InMemorySaver):
    """A checkpointer whose reads fail, as when Supabase is down."""

    def get_tuple(self, config):
        raise RuntimeError("Supabase is down")


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    return client


def application(backend, application_id=APP):
    return backend.get(f"/api/applications/{application_id}").json()


def kinds(backend, application_id=APP):
    steps = backend.get(f"/api/applications/{application_id}/steps").json()
    return [s["kind"] for s in steps]


def saved(application_id=APP):
    thread_id = api.get_application(application_id)["thread_id"]
    return graph.build(None, "").get_state(
        screener.config_for(application_id, thread_id, None)
    )


def sign_off(backend, application_id=APP):
    response = backend.post(
        f"/api/applications/{application_id}/sign-off",
        json={"recruiter_id": "REC-01"},
    )
    assert response.status_code == 200


def queue(*application_ids):
    """A queue agent that hands each application to the screener, then sums up."""
    calls = [
        tool_call("screen_application", {"application_id": a}, call_id=f"q{i}")
        for i, a in enumerate(application_ids)
    ]
    return stub(*calls, AIMessage(content="All done."))


def until_counted():
    yield tool_call("get_screening_input", call_id="1")
    yield counting()
    raise KeyboardInterrupt


def finish_screen(screen):
    return stub(
        tool_call("calculate_score", {"ratings": screen["ratings"]}, call_id="4"),
        tool_call("submit_screen", screen, call_id="5"),
    )


def stopped_run(backend):
    """A run stopped by Ctrl-C partway through APP-5001."""
    screener_llm = stub().model_copy(update={"messages": until_counted()})
    with pytest.raises(KeyboardInterrupt):
        main.run_queue(2, queue(APP), screener_llm)
    run = backend.get("/api/runs/latest").json()
    assert run["finished_at"] is None
    stopped = application(backend)
    assert (stopped["status"], stopped["attempts"]) == ("in_progress", 0)
    return run, stopped


def test_a_stopped_run_is_carried_on_and_finished_by_the_next(backend, make_screen):
    old, stopped = stopped_run(backend)
    screen = make_screen()
    rest = [*screen_script(make_screen())]
    screener_llm = finish_screen(screen)
    screener_llm.messages = iter([*screener_llm.messages, *rest])
    main.run_queue(1, queue("APP-5002"), screener_llm)
    body = application(backend)
    assert (body["status"], body["attempts"]) == ("decided", 0)
    assert body["thread_id"] == stopped["thread_id"]
    assert body["months"] == stopped["months"]
    assert kinds(backend).count("start") == 1
    old_run = backend.get(f"/api/runs/{old['run_id']}").json()
    assert old_run["finished_at"]
    assert old_run["summary"] == main.STOPPED
    assert backend.get("/api/runs/latest").json()["run_id"] != old["run_id"]
    assert application(backend, "APP-5002")["status"] == "decided"


def test_with_nothing_waiting_a_run_still_carries_on_and_finishes(
    backend, make_screen, monkeypatch
):
    old, _ = stopped_run(backend)
    monkeypatch.setattr(api, "waiting_applications", lambda: [])
    summary = main.run_queue(1, queue(), finish_screen(make_screen()))
    assert summary.endswith(main.NOTHING_WAITING)
    assert application(backend)["status"] == "decided"
    assert backend.get(f"/api/runs/{old['run_id']}").json()["finished_at"]


def test_a_rejection_signed_off_while_no_service_ran_is_released_by_the_next_run(
    backend, make_screen, agent_calls
):
    screener.screen_application(APP, None, stub(*screen_script(make_screen("reject"))))
    sign_off(backend)
    assert agent_calls == [APP]  # the recorder: no service was reached
    main.run_queue(1, queue("APP-5002"), stub(*screen_script(make_screen())))
    body = application(backend)
    assert (body["status"], bool(body["released_at"])) == ("decided", True)
    assert kinds(backend).count("release") == 1


def test_carrying_on_a_screened_application_with_no_thread_releases_it(
    backend, make_screen
):
    backend.post(f"/api/applications/{APP}/start", json={"thread_id": "no-thread"})
    backend.post(
        f"/api/applications/{APP}/months",
        json={"roles": [counting().tool_calls[0]["args"]["roles"][0]]},
    )
    backend.post(f"/api/applications/{APP}/screen", json=make_screen())
    report = screener.carry_on(APP, FailingModel(messages=iter([])))
    assert report.startswith(f"{APP}: approve, 60.0, released.")


def test_a_failing_checkpointer_settles_the_carry_on_and_the_next_run_starts(
    backend, make_screen, monkeypatch
):
    old, _ = stopped_run(backend)

    real = checkpoints.checkpointer
    monkeypatch.setattr(checkpoints, "checkpointer", Down)
    report = screener.carry_on(APP, None)
    assert "Supabase is down" in report
    body = application(backend)
    assert (body["status"], body["attempts"]) == ("waiting", 1)
    monkeypatch.setattr(checkpoints, "checkpointer", real)
    main.run_queue(1, queue("APP-5002"), stub(*screen_script(make_screen())))
    assert backend.get(f"/api/runs/{old['run_id']}").json()["finished_at"]
    assert application(backend, "APP-5002")["status"] == "decided"


def test_a_carry_on_whose_model_fails_leaves_nothing_in_progress(backend):
    old, _ = stopped_run(backend)
    main.run_queue(1, queue(), FailingModel(messages=iter([])))
    body = application(backend)
    assert (body["status"], body["attempts"]) == ("waiting", 1)
    assert backend.get(f"/api/runs/{old['run_id']}").json()["finished_at"]
    in_progress = [
        a
        for a in backend.get("/api/applications").json()
        if a["status"] == "in_progress"
    ]
    assert in_progress == []


def test_a_thread_that_ended_with_no_screen_is_settled_with_no_model_call(
    backend, monkeypatch
):
    def killed(*_):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(screener, "settle", killed)
        with pytest.raises(KeyboardInterrupt):
            screener.screen_application(APP, None, stub(AIMessage(content="Done.")))
    assert application(backend)["status"] == "in_progress"
    assert saved().next == ()
    report = screener.carry_on(APP, FailingModel(messages=iter([])))
    body = application(backend)
    assert (body["status"], body["attempts"]) == ("waiting", 1)
    assert screener.NO_SCREEN in report


def test_an_application_started_alone_after_failing_in_a_run_is_left_alone(
    backend, make_screen
):
    run_id = backend.post("/api/runs", json={"cap": 2}).json()["run_id"]
    backend.post(
        f"/api/runs/{run_id}/applications/{APP}/start", json={"thread_id": "in-run"}
    )
    backend.post(f"/api/applications/{APP}/fail", json={"error": "It broke"})
    backend.post(f"/api/applications/{APP}/start", json={"thread_id": "alone"})
    assert APP in backend.get(f"/api/runs/{run_id}").json()["started"]
    main.run_queue(1, queue("APP-5002"), stub(*screen_script(make_screen())))
    body = application(backend)
    assert (body["status"], body["thread_id"]) == ("in_progress", "alone")
    assert backend.get(f"/api/runs/{run_id}").json()["finished_at"]


def resume(application_id=APP):
    with TestClient(service.app) as agent_service:
        return agent_service.post(f"/api/applications/{application_id}/resume")


def test_the_service_resumes_a_signed_off_rejection_and_releases_it_once(
    backend, make_screen
):
    screener.screen_application(APP, None, stub(*screen_script(make_screen("reject"))))
    sign_off(backend)
    assert resume().status_code == 202
    body = application(backend)
    assert (body["status"], bool(body["released_at"])) == ("decided", True)
    assert body["sign_off"]["recruiter_id"] == "REC-01"
    assert resume().status_code == 202
    assert kinds(backend).count("release") == 1


def test_the_service_leaves_a_thread_that_has_not_paused(
    backend, make_screen, monkeypatch
):
    real = api.get_application
    reads = []

    def read(application_id):
        record = real(application_id)
        if record["status"] == "waiting_for_sign_off":
            reads.append(record)
            if len(reads) == 2:  # the sign_off node's read fails
                raise RuntimeError("The backend is down")
        return record

    monkeypatch.setattr(api, "get_application", read)
    screener.screen_application(APP, None, stub(*screen_script(make_screen("reject"))))
    monkeypatch.setattr(api, "get_application", real)
    sign_off(backend)
    before = len(list(checkpoints.checkpointer().list(None)))
    assert resume().status_code == 202
    assert application(backend)["released_at"] is None
    assert len(list(checkpoints.checkpointer().list(None))) == before
    report = screener.carry_on(APP, None)
    assert "released" in report


@pytest.mark.parametrize("application_id", ["APP-5002", "APP-5003", "APP-5020"])
def test_the_service_leaves_waiting_decided_and_held_applications_alone(
    backend, make_screen, application_id
):
    if application_id == "APP-5003":
        screener.screen_application(
            application_id, None, stub(*screen_script(make_screen()))
        )
    if application_id == "APP-5020":
        script = screen_script(make_screen("hold", k4="unclear"))
        screener.screen_application(application_id, None, stub(*script))
    before = application(backend, application_id)
    assert resume(application_id).status_code == 202
    assert application(backend, application_id) == before


def test_a_failed_resume_leaves_the_rejection_for_the_next_run(
    backend, make_screen, monkeypatch, caplog
):
    screener.screen_application(APP, None, stub(*screen_script(make_screen("reject"))))
    sign_off(backend)

    real = checkpoints.checkpointer
    monkeypatch.setattr(checkpoints, "checkpointer", Down)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert resume().status_code == 202
    assert any(
        r.getMessage().startswith(f"{APP}: could not be resumed")
        for r in caplog.records
    )
    assert application(backend)["status"] == "in_progress"
    monkeypatch.setattr(checkpoints, "checkpointer", real)
    main.run_queue(1, queue("APP-5002"), stub(*screen_script(make_screen())))
    assert application(backend)["status"] == "decided"


def test_screening_alone_carries_on_an_application_left_in_progress(
    backend, make_screen
):
    screen = make_screen()
    first = stub().model_copy(update={"messages": until_counted()})
    with pytest.raises(KeyboardInterrupt):
        screener.screen_alone(APP, first)
    stopped = application(backend)
    report = screener.screen_alone(APP, finish_screen(screen))
    body = application(backend)
    assert report.startswith(f"{APP}: approve, 60.0, released.")
    assert (body["thread_id"], body["attempts"]) == (stopped["thread_id"], 0)


def test_screening_alone_a_waiting_application_screens_it(backend, make_screen):
    report = screener.screen_alone(APP, stub(*screen_script(make_screen())))
    assert report.startswith(f"{APP}: approve, 60.0, released.")


def test_an_unscreened_application_with_no_checkpoint_starts_on_its_thread(
    backend, make_screen
):
    backend.post(f"/api/applications/{APP}/start", json={"thread_id": "saved-id"})
    report = screener.carry_on(APP, stub(*screen_script(make_screen())))
    body = application(backend)
    assert report.startswith(f"{APP}: approve, 60.0, released.")
    assert (body["thread_id"], body["attempts"]) == ("saved-id", 0)


def test_carrying_on_an_application_not_in_progress_leaves_it(backend):
    assert screener.carry_on(APP, None) == f"{APP}: waiting, left as it is"
    assert application(backend)["status"] == "waiting"


def test_carrying_on_with_the_backend_down_returns_a_line(backend, monkeypatch):
    def down(application_id):
        raise RuntimeError("The backend is down")

    monkeypatch.setattr(api, "get_application", down)
    assert screener.carry_on(APP, None).startswith(f"{APP}: could not be carried on")
    assert screener.resume_if_paused(APP).startswith(f"{APP}: could not be resumed")


def test_a_carry_on_whose_outcome_cannot_be_read_returns_a_line(backend, monkeypatch):
    backend.post(f"/api/applications/{APP}/start", json={"thread_id": "t"})

    def unreadable(application_id, error):
        raise RuntimeError("The backend is down")

    monkeypatch.setattr(screener, "settle", unreadable)
    report = screener.carry_on(APP, FailingModel(messages=iter([])))
    assert report.startswith(f"{APP}: the outcome could not be recorded")


def test_screening_alone_an_unknown_application_says_it_could_not_start(backend):
    assert screener.screen_alone("APP-9999", None).startswith(
        "APP-9999: could not start: "
    )


def test_the_service_builds_its_checkpointer_once_before_any_request(
    backend, make_screen, monkeypatch
):
    built = []

    class Counted(InMemorySaver):
        def __init__(self):
            built.append(self)
            super().__init__()

    monkeypatch.setattr(checkpoints, "InMemorySaver", Counted)
    with TestClient(service.app):
        assert len(built) == 1
