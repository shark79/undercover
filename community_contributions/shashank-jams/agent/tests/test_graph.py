"""The screener's graph: pauses, releases, restarts and failures, on a stub model."""

from contextlib import nullcontext

import httpx
import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent import api, checkpoints, graph, screener, tools
from agent.tests.stubs import FailingModel, counting, screen_script, stub, tool_call

APP = "APP-5001"


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    return client


def application(backend, application_id=APP):
    return backend.get(f"/api/applications/{application_id}").json()


def kinds(backend, application_id=APP):
    steps = backend.get(f"/api/applications/{application_id}/steps").json()
    return [s["kind"] for s in steps]


def state_of(application_id=APP):
    thread_id = api.get_application(application_id)["thread_id"]
    compiled = graph.build(None, "Screen it.")
    return compiled.get_state(screener.config_for(application_id, thread_id, None))


def carry_on_thread(application_id, llm):
    """Invoke an application's saved thread again, from where it stopped."""
    thread_id = api.get_application(application_id)["thread_id"]
    screener.run_graph(application_id, thread_id, None, llm, None)


def sign_off(backend, application_id=APP):
    response = backend.post(
        f"/api/applications/{application_id}/sign-off",
        json={"recruiter_id": "REC-01"},
    )
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize(
    ("application_id", "k4"), [("APP-5001", "pass"), ("APP-5009", "fail")]
)
def test_an_approve_and_a_k4_rejection_are_released_straight_after_the_screen(
    backend, make_screen, application_id, k4
):
    decision = "approve" if k4 == "pass" else "reject"
    script = screen_script(make_screen(decision, k4=k4))
    report = screener.screen_application(application_id, None, stub(*script))
    body = application(backend, application_id)
    assert (body["status"], bool(body["released_at"])) == ("decided", True)
    assert kinds(backend, application_id).count("release") == 1
    assert "released" in report
    paused = state_of(application_id)
    assert (paused.next, paused.interrupts) == ((), ())


def test_a_rejection_that_needs_a_sign_off_waits_at_sign_off(backend, make_screen):
    report = screener.screen_application(
        APP, None, stub(*screen_script(make_screen("reject")))
    )
    paused = state_of()
    assert paused.next == ("sign_off",)
    assert len(paused.interrupts) == 1
    body = application(backend)
    assert (body["status"], body["released_at"]) == ("waiting_for_sign_off", None)
    assert "waiting for sign-off" in report


def test_a_hold_ends_the_graph_with_nothing_released(backend, make_screen):
    script = screen_script(make_screen("hold", k4="unclear"))
    screener.screen_application("APP-5020", None, stub(*script))
    body = application(backend, "APP-5020")
    assert (body["status"], body["released_at"]) == ("decided", None)
    assert "release" not in kinds(backend, "APP-5020")
    ended = state_of("APP-5020")
    assert (ended.next, ended.interrupts) == ((), ())


def test_a_sign_off_resumes_the_thread_and_releases_once(
    backend, make_screen, monkeypatch
):
    real = api.release_decision
    releases = []

    def counted(application_id):
        releases.append(application_id)
        return real(application_id)

    monkeypatch.setattr(api, "release_decision", counted)
    screener.screen_application(APP, None, stub(*screen_script(make_screen("reject"))))
    signed = sign_off(backend)["sign_off"]
    thread_id = application(backend)["thread_id"]
    config = screener.config_for(APP, thread_id, None)
    compiled = graph.build(None, "Screen it.")
    paused_at = compiled.get_state(config).config
    context = tools.ScreenerContext(APP, None)
    compiled.invoke(Command(resume=signed), config, context=context)
    body = application(backend)
    assert (body["status"], bool(body["released_at"])) == ("decided", True)
    # Resume again from the paused checkpoint, as a second process would.
    compiled.invoke(Command(resume=signed), paused_at, context=context)
    assert application(backend)["released_at"] == body["released_at"]
    assert kinds(backend).count("release") == 1
    assert releases == [APP, APP]  # the second resume reached the backend again


def test_a_sign_off_saved_before_the_pause_is_released_with_no_pause(
    backend, make_screen, monkeypatch
):
    real = api.get_application
    seen = []

    def signed_on_the_way(application_id):
        record = real(application_id)
        if record["status"] == "waiting_for_sign_off":
            seen.append(record)
            if len(seen) == 1:  # route reads it waiting; the sign-off lands now
                sign_off(backend)
        return record

    paused = []
    monkeypatch.setattr(graph, "interrupt", paused.append)
    monkeypatch.setattr(api, "get_application", signed_on_the_way)
    screener.screen_application(APP, None, stub(*screen_script(make_screen("reject"))))
    monkeypatch.setattr(api, "get_application", real)
    assert paused == []  # the sign_off node read it signed off, and didn't pause
    assert len(seen) == 1
    assert application(backend)["status"] == "decided"
    assert state_of().interrupts == ()
    assert kinds(backend).count("release") == 1


def test_a_sign_off_after_the_pause_is_resumed_by_the_screener_itself(
    backend, make_screen, monkeypatch
):
    real = api.get_application
    waiting_reads = []

    def signed_after_the_pause(application_id):
        record = real(application_id)
        if record["status"] == "waiting_for_sign_off":
            waiting_reads.append(record)
            # The route node reads first, then the sign_off node, then the
            # screener once the graph has paused.
            if len(waiting_reads) == 3:
                sign_off(backend)
                return real(application_id)
        return record

    monkeypatch.setattr(api, "get_application", signed_after_the_pause)
    screener.screen_application(APP, None, stub(*screen_script(make_screen("reject"))))
    monkeypatch.setattr(api, "get_application", real)
    body = application(backend)
    assert (body["status"], bool(body["released_at"])) == ("decided", True)
    assert kinds(backend).count("release") == 1
    assert len(waiting_reads) == 3


def test_a_stopped_screen_carries_on_from_its_last_step(backend, make_screen):
    screen = make_screen()

    def until_counted():
        yield tool_call("get_screening_input", call_id="1")
        yield counting()
        raise KeyboardInterrupt

    first = stub().model_copy(update={"messages": until_counted()})
    with pytest.raises(KeyboardInterrupt):
        screener.screen_application(APP, None, first)
    stopped = application(backend)
    assert (stopped["status"], stopped["attempts"]) == ("in_progress", 0)
    assert stopped["months"]
    rest = stub(
        tool_call("calculate_score", {"ratings": screen["ratings"]}, call_id="4"),
        tool_call("submit_screen", screen, call_id="5"),
    )
    carry_on_thread(APP, rest)
    body = application(backend)
    assert (body["status"], body["attempts"]) == ("decided", 0)
    assert body["months"] == stopped["months"]
    assert body["thread_id"] == stopped["thread_id"]
    steps = backend.get(f"/api/applications/{APP}/steps").json()
    calls = [s["detail"].split()[0] for s in steps if s["kind"] == "tool_call"]
    assert calls.count("get_screening_input") == 1
    assert calls.count("calculate_months") == 1
    assert len(rest.calls) == 2


def test_a_model_error_fails_the_attempt_and_the_next_starts_afresh(
    backend, make_screen
):
    first = FailingModel(messages=iter([]))
    screener.screen_application(APP, None, first)
    failed = application(backend)
    assert (failed["status"], failed["attempts"], failed["months"]) == (
        "waiting",
        1,
        None,
    )
    screener.screen_application(APP, None, stub(*screen_script(make_screen())))
    assert application(backend)["thread_id"] != failed["thread_id"]


def run_two(backend, make_screen, llm_first):
    """A run whose first application hits a failure after its screen, then a second."""
    body = {
        "kind": "dispatch",
        "at_once": 2,
        "set": None,
        "tiny": None,
        "model": "test-model",
        "effort": "low",
    }
    run_id = backend.post("/api/runs", json=body).json()["run_id"]
    screener.screen_application(APP, run_id, llm_first)
    first = application(backend)
    second_report = screener.screen_application(
        "APP-5002", run_id, stub(*screen_script(make_screen()))
    )
    return first, second_report


def assert_screened_and_carried_on(backend, first, second_report):
    assert first["screen"]
    assert first["status"] == "in_progress"
    assert first["released_at"] is None
    assert second_report.startswith("APP-5002: approve")
    carry_on_thread(APP, None)
    body = application(backend)
    assert (body["status"], bool(body["released_at"])) == ("decided", True)


def test_a_failed_release_leaves_the_screen_and_the_run_goes_on(
    backend, make_screen, monkeypatch
):
    real = api.release_decision
    calls = []

    def down_once(application_id):
        calls.append(application_id)
        if len(calls) == 1:
            raise httpx.ConnectError("The backend is down")
        return real(application_id)

    monkeypatch.setattr(api, "release_decision", down_once)
    first, second = run_two(backend, make_screen, stub(*screen_script(make_screen())))
    assert_screened_and_carried_on(backend, first, second)


class FailingPut(InMemorySaver):
    """A checkpointer that fails on the write after the screen is accepted."""

    armed = False

    def put(self, config, checkpoint, metadata, new_versions):
        if self.armed:
            self.armed = False
            raise RuntimeError("Supabase is down")
        return super().put(config, checkpoint, metadata, new_versions)


def test_a_checkpoint_that_fails_after_the_screen_leaves_it_and_the_run_goes_on(
    backend, make_screen, monkeypatch
):
    saver = FailingPut()
    monkeypatch.setattr(checkpoints, "checkpointer", lambda: saver)
    real = api.submit_screen

    def then_fail_the_next_write(application_id, screen):
        result = real(application_id, screen)
        saver.armed = application_id == APP
        return result

    monkeypatch.setattr(api, "submit_screen", then_fail_the_next_write)
    first, second = run_two(backend, make_screen, stub(*screen_script(make_screen())))
    assert_screened_and_carried_on(backend, first, second)


def test_a_failed_read_after_the_screen_leaves_it_and_the_run_goes_on(
    backend, make_screen, monkeypatch
):
    real_submit, real_read = api.submit_screen, api.get_application
    armed = []

    def submit(application_id, screen):
        result = real_submit(application_id, screen)
        if application_id == APP and not armed:
            armed.append("the next read fails")
        return result

    def read(application_id):
        if armed == ["the next read fails"]:
            armed.append("failed once")
            raise httpx.ConnectError("The backend is down")
        return real_read(application_id)

    monkeypatch.setattr(api, "submit_screen", submit)
    monkeypatch.setattr(api, "get_application", read)
    first, second = run_two(backend, make_screen, stub(*screen_script(make_screen())))
    assert_screened_and_carried_on(backend, first, second)


def test_a_failed_read_at_sign_off_leaves_the_rejection_waiting(
    backend, make_screen, monkeypatch
):
    real = api.get_application
    waiting_reads = []

    def read(application_id):
        record = real(application_id)
        if record["status"] == "waiting_for_sign_off":
            waiting_reads.append(record)
            if len(waiting_reads) == 2:  # the sign_off node's read
                raise httpx.ConnectError("The backend is down")
        return record

    monkeypatch.setattr(api, "get_application", read)
    body, second = run_two(
        backend, make_screen, stub(*screen_script(make_screen("reject")))
    )
    monkeypatch.setattr(api, "get_application", real)
    assert body["screen"]
    assert body["status"] == "waiting_for_sign_off"
    assert second.startswith("APP-5002: approve")
    assert state_of().next == ("sign_off",)
    assert state_of().interrupts == ()
    sign_off(backend)
    carry_on_thread(APP, None)
    assert application(backend)["status"] == "decided"


def test_a_screen_in_the_same_turn_as_another_call_still_routes(backend, make_screen):
    screen = make_screen("reject")
    both = AIMessage(
        content="",
        tool_calls=[
            {"name": "submit_screen", "args": screen, "id": "a"},
            {
                "name": "calculate_score",
                "args": {"ratings": screen["ratings"]},
                "id": "b",
            },
        ],
    )
    screener.screen_application(APP, None, stub(counting(), both))
    assert state_of().next == ("sign_off",)


def test_the_same_failure_twice_across_a_restart_ends_the_attempt(backend):
    def unknown():
        return tool_call("read_sections", {"ids": ["rubric-99"]}, call_id="x")

    def then_stop():
        yield unknown()
        raise KeyboardInterrupt

    first = stub().model_copy(update={"messages": then_stop()})
    with pytest.raises(KeyboardInterrupt):
        screener.screen_application(APP, None, first)
    thread_id = application(backend)["thread_id"]
    error = screener.try_screen(APP, thread_id, None, stub(unknown()), None)
    assert "failed twice in a row" in error
