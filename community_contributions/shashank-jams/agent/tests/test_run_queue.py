import json
from contextlib import nullcontext
from itertools import count

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agent import api, main, tools
from agent.tests.stubs import (
    FailingModel,
    FlakyModel,
    InterruptedModel,
    screen_script,
    stub,
    tool_call,
)

ids = count()


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.delenv("MODEL_BASE_URL", raising=False)
    return client


def waiting(backend):
    queue = backend.get("/api/applications").json()
    return [a["application_id"] for a in queue if a["status"] == "waiting"]


def application(backend, application_id):
    return backend.get(f"/api/applications/{application_id}").json()


def steps(backend, application_id):
    return backend.get(f"/api/applications/{application_id}/steps").json()


def todos(*pairs):
    items = [{"application_id": a, "state": s} for a, s in pairs]
    return tool_call("write_todos", {"todos": items}, f"todos-{next(ids)}")


def screen(application_id, call_id=None):
    return tool_call(
        "screen_application",
        {"application_id": application_id},
        call_id or application_id,
    )


def run_finished(backend):
    return latest(backend)["finished_at"]


def latest(backend):
    return backend.get("/api/runs/latest").json()


def test_the_queue_agents_tools_are_exactly_these():
    names = [t.name for t in tools.QUEUE_TOOLS]
    assert names == ["list_waiting_applications", "write_todos", "screen_application"]


def test_a_run_with_a_cap_of_two_screens_two_and_leaves_the_rest(backend, make_screen):
    queue = waiting(backend)
    first, second = queue[:2]
    plan = [(first, "to_do"), (second, "to_do")]
    replies = [
        tool_call("list_waiting_applications", call_id="list"),
        todos(*plan),
        screen(first),
        todos((first, "done"), (second, "in_progress")),
        screen(second),
        todos((first, "done"), (second, "done")),
        AIMessage(content="Screened two applications."),
    ]
    screens = [*screen_script(make_screen()), *screen_script(make_screen())]
    summary = main.run_queue(2, stub(*replies), stub(*screens))
    assert summary == "Screened two applications."
    run = latest(backend)
    assert run["cap"] == 2
    assert run["todos"] == [
        {"application_id": first, "state": "done"},
        {"application_id": second, "state": "done"},
    ]
    assert run["summary"] == summary
    assert run["finished_at"]
    assert waiting(backend) == queue[2:]
    assert len(waiting(backend)) == 23


def test_the_cap_is_the_number_waiting_when_none_is_given(backend):
    replies = [AIMessage(content="Done."), AIMessage(content="Done again.")]
    main.run_queue(None, stub(*replies))
    assert latest(backend)["cap"] == 25


def test_a_third_application_on_a_cap_of_two_is_refused(backend, make_screen):
    first, second, third = waiting(backend)[:3]
    replies = [
        screen(first),
        screen(second),
        screen(third),
        AIMessage(content="Stopped at the cap."),
    ]
    screens = [*screen_script(make_screen()), *screen_script(make_screen())]
    main.run_queue(2, stub(*replies), stub(*screens))
    assert application(backend, third)["status"] == "waiting"
    assert steps(backend, third) == []


def test_a_to_do_list_longer_than_the_cap_is_refused(backend, make_screen):
    first, second = waiting(backend)[:2]
    replies = [
        todos((first, "to_do"), (second, "to_do")),
        AIMessage(content="Done."),
        AIMessage(content="Done again."),
    ]
    llm = stub(*replies)
    main.run_queue(1, llm)
    assert latest(backend)["todos"] == []
    assert llm.calls[0][-1].content == "Work the queue. This run's cap is 1."
    refusal = llm.calls[1][-1].content
    assert refusal.startswith(
        "Refused (422): The list has more applications than the run's cap of 1\n"
        "A correct call looks like: write_todos("
    )


def test_a_retry_listed_twice_is_within_the_cap(backend):
    first = waiting(backend)[0]
    replies = [
        todos((first, "done"), (first, "to_do")),
        AIMessage(content="Done."),
        AIMessage(content="Done again."),
    ]
    main.run_queue(1, stub(*replies))
    assert len(latest(backend)["todos"]) == 2


def test_a_failed_application_does_not_stop_the_run_and_is_tried_again(
    backend, make_screen
):
    first, second = waiting(backend)[:2]
    replies = [
        screen(first, "a"),
        screen(second),
        screen(first, "b"),
        AIMessage(content="All done."),
    ]
    screens = [*screen_script(make_screen()), *screen_script(make_screen())]
    llm = FlakyModel(messages=iter(screens), failures=1)
    main.run_queue(2, stub(*replies), llm)
    body = application(backend, first)
    assert (body["status"], body["attempts"]) == ("decided", 1)
    assert application(backend, second)["status"] == "decided"
    recorded = [(s["kind"], s["detail"]) for s in steps(backend, first)]
    assert sum(k == "error" for k, _ in recorded) == 1
    results = [d for k, d in recorded if k == "tool_result"]
    assert sum(d.startswith("Accepted") for d in results) == 1
    assert [k for k, _ in recorded].count("release") == 1


def test_a_malformed_count_twice_fails_one_attempt_and_the_run_goes_on(
    backend, make_screen
):
    first, second = waiting(backend)[:2]
    replies = [
        screen(first, "a"),
        screen(second),
        screen(first, "b"),
        AIMessage(content="All done."),
    ]
    bad = {"roles": [{"title": "Engineer"}]}
    screens = [
        tool_call("calculate_months", bad, "1"),
        tool_call("calculate_months", bad, "2"),
        *screen_script(make_screen()),
        *screen_script(make_screen()),
    ]
    main.run_queue(2, stub(*replies), stub(*screens))
    body = application(backend, first)
    assert (body["status"], body["attempts"]) == ("decided", 1)
    assert application(backend, second)["status"] == "decided"
    assert run_finished(backend)


def test_a_count_with_the_backend_down_fails_one_attempt_and_the_run_goes_on(
    backend, make_screen, monkeypatch
):
    first, second = waiting(backend)[:2]
    real = api.calculate_months
    calls = count()

    def down_once(application_id, roles):
        if next(calls) == 0:
            raise RuntimeError("The backend went away")
        return real(application_id, roles)

    monkeypatch.setattr(api, "calculate_months", down_once)
    replies = [
        screen(first, "a"),
        screen(second),
        screen(first, "b"),
        AIMessage(content="All done."),
    ]
    screens = [
        tool_call("calculate_months", {"roles": []}, "1"),
        *screen_script(make_screen()),
        *screen_script(make_screen()),
    ]
    main.run_queue(2, stub(*replies), stub(*screens))
    assert application(backend, first)["attempts"] == 1
    assert application(backend, second)["status"] == "decided"
    assert application(backend, first)["status"] == "decided"
    assert run_finished(backend)


def test_an_application_that_fails_twice_is_left_for_a_recruiter(backend):
    first = waiting(backend)[0]
    replies = [
        screen(first, "a"),
        screen(first, "b"),
        todos((first, "left_for_recruiter")),
        AIMessage(content="One left for a recruiter."),
    ]
    main.run_queue(1, stub(*replies), FailingModel(messages=iter([])))
    assert application(backend, first)["status"] == "left_for_recruiter"
    run = latest(backend)
    assert run["todos"] == [{"application_id": first, "state": "left_for_recruiter"}]
    assert run["finished_at"]


def test_only_an_application_that_failed_twice_can_be_left_for_a_recruiter(
    backend, make_screen
):
    first = waiting(backend)[0]
    replies = [
        screen(first),
        todos((first, "left_for_recruiter")),
        todos((first, "done")),
        AIMessage(content="Done."),
    ]
    reject = make_screen("reject")
    main.run_queue(1, stub(*replies), stub(*screen_script(reject)))
    assert application(backend, first)["status"] == "waiting_for_sign_off"
    assert latest(backend)["todos"] == [{"application_id": first, "state": "done"}]


def test_a_hold_is_done_on_the_to_do_list(backend, make_screen):
    first = waiting(backend)[0]
    replies = [screen(first), todos((first, "done")), AIMessage(content="Done.")]
    hold = make_screen("hold")
    main.run_queue(1, stub(*replies), stub(*screen_script(hold)))
    assert application(backend, first)["screen"]["decision"] == "hold"
    assert latest(backend)["todos"] == [{"application_id": first, "state": "done"}]


def test_a_queue_agent_that_stops_early_is_sent_the_missed_application(
    backend, make_screen
):
    first, second, third = waiting(backend)[:3]
    replies = [
        screen(first),
        AIMessage(content="Finished."),
        screen(second),
        AIMessage(content="Finished for real."),
    ]
    screens = [*screen_script(make_screen()), *screen_script(make_screen())]
    llm = stub(*replies)
    summary = main.run_queue(2, llm, stub(*screens))
    assert application(backend, second)["status"] == "decided"
    assert summary == "Finished for real."
    nudged = [m for c in llm.calls for m in c if isinstance(m, HumanMessage)]
    assert any(second in m.content and third not in m.content for m in nudged)


def test_a_missed_application_still_not_screened_is_named_in_the_summary(backend):
    replies = [AIMessage(content="Finished."), AIMessage(content="Still finished.")]
    summary = main.run_queue(1, stub(*replies))
    assert summary.startswith("Still finished.")
    assert "APP-5001" in summary.split("\n")[1]


def test_an_application_started_alone_stays_in_progress_through_a_whole_run(
    backend, make_screen
):
    backend.post("/api/applications/APP-5003/start", json={"thread_id": "t0"})
    replies = [screen("APP-5001"), AIMessage(content="Done.")]
    main.run_queue(1, stub(*replies), stub(*screen_script(make_screen())))
    body = application(backend, "APP-5003")
    assert (body["status"], body["attempts"]) == ("in_progress", 0)
    assert not [s for s in steps(backend, "APP-5003") if s["kind"] == "error"]
    assert application(backend, "APP-5001")["status"] == "decided"


def test_an_unfinished_run_is_finished_by_the_next_run(backend):
    old = backend.post("/api/runs", json={"cap": 1}).json()["run_id"]
    main.run_queue(1, stub(AIMessage(content="Nothing to do.")))
    finished = backend.get(f"/api/runs/{old}").json()
    assert (bool(finished["finished_at"]), finished["summary"]) == (True, main.STOPPED)
    assert latest(backend)["run_id"] != old


def test_a_wrong_left_for_recruiter_is_refused_by_the_backend_and_told_to_the_model(
    backend,
):
    first = waiting(backend)[0]
    llm = stub(todos((first, "left_for_recruiter")), AIMessage(content="Done."))
    main.run_queue(1, llm)
    told = llm.calls[1][-1].content
    assert told.startswith(f"Refused (422): {first} has not failed 2 times")
    assert latest(backend)["todos"] == []


def test_the_same_refusal_twice_does_not_stop_the_queue_agent(backend):
    first, second = waiting(backend)[:2]
    plan = [(first, "to_do"), (second, "to_do")]
    replies = [todos(*plan), todos(*plan), AIMessage(content="Done.")]
    summary = main.run_queue(1, stub(*replies, AIMessage(content="Done again.")))
    assert not summary.startswith("The run stopped")
    assert summary.startswith("Done.") or summary.startswith("Done again.")


def test_two_applications_in_one_model_turn_on_a_cap_of_one_start_only_one(
    backend, make_screen
):
    first, second = waiting(backend)[:2]
    both = AIMessage(
        content="",
        tool_calls=[
            {"name": "screen_application", "args": {"application_id": a}, "id": a}
            for a in (first, second)
        ],
    )
    llm = stub(both, AIMessage(content="Done."))
    main.run_queue(1, llm, stub(*screen_script(make_screen())))
    statuses = {a: application(backend, a)["status"] for a in (first, second)}
    assert sorted(statuses.values()) == ["decided", "waiting"]
    loser = next(a for a, status in statuses.items() if status == "waiting")
    assert steps(backend, loser) == []
    replies = [m.content for m in llm.calls[1] if m.type == "tool"]
    refused = [r for r in replies if "could not start" in r]
    assert len(refused) == 1
    assert refused[0].startswith(f"{loser}: could not start: ")


def test_a_backend_error_reading_one_outcome_is_retried_and_the_run_goes_on(
    backend, make_screen, monkeypatch
):
    first, second = waiting(backend)[:2]
    real = api.get_application
    seen = []

    def flaky(application_id):
        record = real(application_id)
        if record["status"] == "decided" and not seen:  # the first outcome read
            seen.append(application_id)
            raise RuntimeError("The backend hiccuped")
        return record

    monkeypatch.setattr(api, "get_application", flaky)
    replies = [screen(first), screen(second), AIMessage(content="All done.")]
    llm = stub(*replies)
    screens = [*screen_script(make_screen()), *screen_script(make_screen())]
    summary = main.run_queue(2, llm, stub(*screens))
    assert summary == "All done."
    told = [m.content for m in llm.calls[2] if m.type == "tool"]
    assert told[0].startswith(f"{first}: approve, 60.0, released.")
    assert told[1].startswith(f"{second}: approve, 60.0, released.")
    assert application(backend, first)["status"] == "decided"
    assert run_finished(backend)


def test_a_failed_screen_whose_settling_fails_once_does_not_block_the_run(
    backend, make_screen, monkeypatch
):
    first, second = waiting(backend)[:2]
    real = api.fail_screening
    tries = []

    def flaky(application_id, error):
        tries.append(application_id)
        if len(tries) == 1:
            raise api.Refused(500, "database is locked")
        return real(application_id, error)

    monkeypatch.setattr(api, "fail_screening", flaky)
    replies = [
        screen(first, "a"),
        screen(second),
        screen(first, "b"),
        AIMessage(content="All done."),
    ]
    screens = [*screen_script(make_screen()), *screen_script(make_screen())]
    main.run_queue(2, stub(*replies), FlakyModel(messages=iter(screens), failures=1))
    assert application(backend, second)["status"] == "decided"
    body = application(backend, first)
    assert (body["status"], body["attempts"]) == ("decided", 1)


def test_a_queue_agent_that_fails_midway_finishes_the_run(backend):
    def script():
        yield screen("APP-5001")
        raise RuntimeError("The model timed out")

    llm = stub().model_copy(update={"messages": script()})
    summary = main.run_queue(2, llm, FailingModel(messages=iter([])))
    run = latest(backend)
    assert run["summary"] == summary
    assert summary == "The run stopped: The model timed out"
    assert run["finished_at"]
    queue = backend.get("/api/applications").json()
    assert "in_progress" not in {a["status"] for a in queue}


def test_an_interrupt_leaves_the_run_and_its_application_for_the_next_run(backend):
    llm = stub(screen("APP-5001"))
    with pytest.raises(KeyboardInterrupt):
        main.run_queue(1, llm, InterruptedModel(messages=iter([])))
    run = latest(backend)
    assert (run["finished_at"], run["summary"]) == (None, None)
    body = application(backend, "APP-5001")
    assert (body["status"], body["attempts"]) == ("in_progress", 0)


def test_nothing_waiting_starts_no_run(backend):
    for application_id in [
        a["application_id"] for a in backend.get("/api/applications").json()
    ]:
        for _ in range(2):
            backend.post(
                f"/api/applications/{application_id}/start", json={"thread_id": "t"}
            )
            backend.post(
                f"/api/applications/{application_id}/fail", json={"error": "x"}
            )
    assert main.run_queue(None, stub()) == "No applications are waiting"
    assert latest(backend) is None


def test_the_waiting_list_has_the_id_the_date_and_the_attempts(backend):
    listed = json.loads(tools.list_waiting_applications.invoke({}))
    assert listed[0] == {
        "application_id": "APP-5001",
        "submitted_on": application(backend, "APP-5001")["submitted_on"],
        "attempts": 0,
    }
    assert len(listed) == 25
