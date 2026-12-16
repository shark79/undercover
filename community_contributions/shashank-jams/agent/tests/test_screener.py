import json
import re
from contextlib import nullcontext
from itertools import count

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from agent import api, models, screener, tools
from agent.tests.stubs import FailingModel, counting, screen_script, stub, tool_call
from backend import documents
from backend.schemas import Screen

APP = "APP-5001"
BASE = f"/api/applications/{APP}"


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.delenv("MODEL_BASE_URL", raising=False)
    return client


@pytest.fixture
def forcing(monkeypatch):
    listed = {models.DEFAULT_MODEL: ["structured_outputs"]}
    monkeypatch.setattr(models, "openrouter_models", lambda: listed)


def steps(backend):
    return backend.get(f"{BASE}/steps").json()


def results(backend):
    return [s["detail"] for s in steps(backend) if s["kind"] == "tool_result"]


def application(backend):
    return backend.get(BASE).json()


def test_the_screeners_tools_are_exactly_these():
    names = [t.name for t in tools.SCREENER_TOOLS]
    assert names == [
        "get_screening_input",
        "get_candidate_history",
        "read_sections",
        "calculate_months",
        "calculate_score",
        "submit_screen",
        "release_decision",
    ]


def test_the_first_model_call_holds_only_the_instructions_and_one_message(
    backend, make_screen
):
    llm = stub(*screen_script(make_screen()))
    screener.screen_application(APP, None, llm)
    first = llm.calls[0]
    assert [type(m) for m in first] == [SystemMessage, HumanMessage]
    assert first[0].content == backend.get("/api/instructions").json()["screen"]
    assert first[1].content == "Screen APP-5001."


def test_the_contents_at_the_end_of_the_instructions_match_the_sections(backend):
    text = backend.get("/api/instructions").json()["screen"]
    contents = text.split("## Contents")[1]
    listed = re.findall(r"^- (\S+): (.+)$", contents, re.MULTILINE)
    served = [(s.section_id, s.title) for s in documents.all_sections()]
    assert listed == served


def test_a_full_screen_reads_three_sections_in_one_call(backend, make_screen):
    screener.screen_application(APP, None, stub(*screen_script(make_screen())))
    body = application(backend)
    assert body["status"] == "decided"
    assert body["released_at"]
    recorded = steps(backend)
    reads = [s["detail"] for s in recorded if s["kind"] == "read"]
    assert [r.split(":")[0] for r in reads] == ["rubric-5", "rubric-3", "rubric-4"]
    assert reads[1] == "rubric-3: Knock-outs"
    calls = [s["detail"] for s in recorded if s["kind"] == "tool_call"]
    assert sum(c.startswith("read_sections") for c in calls) == 1
    assert "## 5. Hold reasons" in results(backend)[2]
    assert body["months"]["K1"]["result"] == "pass"
    assert body["months"]["roles"][0]["title"] == "Engineer, Acme"


def test_an_unknown_section_comes_back_as_a_refusal_and_reads_nothing(
    backend, make_screen
):
    replies = [
        tool_call("read_sections", {"ids": ["rubric-3", "rubric-99"]}),
        AIMessage(content="Done."),
    ]
    screener.screen_application(APP, None, stub(*replies))
    assert results(backend)[0].startswith("Refused (404)")
    assert not [s for s in steps(backend) if s["kind"] == "read"]


def test_the_report_comes_from_the_stored_screen_not_the_models_text(
    backend, make_screen
):
    replies = screen_script(make_screen(), rationale="I rejected this one.")
    report = screener.screen_application(APP, None, stub(*replies))
    assert report == (
        "APP-5001: approve, 60.0, released. The candidate meets the bar on C1 and C3."
    )


def test_submit_and_release_reply_with_one_short_line(backend, make_screen):
    screener.screen_application(APP, None, stub(*screen_script(make_screen())))
    found = results(backend)
    assert found[5] == "Accepted: approve, score 60.0, ready to release"
    assert found[6] == "Released"


def test_a_rejection_reports_waiting_for_sign_off(backend, make_screen):
    replies = screen_script(make_screen("reject"))
    report = screener.screen_application(APP, None, stub(*replies))
    assert report.startswith("APP-5001: reject, 60.0, waiting for sign-off.")
    assert results(backend)[5] == "Accepted: reject, score 60.0, waiting for sign-off"
    assert results(backend)[6].startswith("Refused (409)")


def test_a_hold_reports_a_hold_for_a_recruiter(backend, make_screen):
    report = screener.screen_application(
        APP, None, stub(*screen_script(make_screen("hold"), release=False))
    )
    assert report.startswith("APP-5001: hold, 60.0, a hold for a recruiter.")


def test_an_approve_that_was_never_released_says_so(backend, make_screen):
    replies = screen_script(make_screen(), release=False)
    report = screener.screen_application(APP, None, stub(*replies))
    assert report.startswith("APP-5001: approve, 60.0, not released.")


def own_and_forced(make_screen):
    own = make_screen("reject", rating=1)
    forced = Screen(**make_screen("approve", rating=3))
    return own, forced


def test_a_forcing_server_replaces_the_models_screen(backend, forcing, make_screen):
    own, forced = own_and_forced(make_screen)
    llm = stub(*screen_script(own, release=False), forced=[forced])
    screener.screen_application(APP, None, llm)
    assert application(backend)["screen"]["score"] == 60.0
    calls = [s["detail"] for s in steps(backend) if s["kind"] == "tool_call"]
    assert any(c.startswith("submit_screen (forced) {") for c in calls)
    asked = [c for c in llm.calls if c[-1].content.startswith("Write the screen")]
    assert len(asked) == 1
    assert isinstance(asked[0][-1], HumanMessage)
    assert not llm.forced


def test_a_server_that_cannot_force_uses_the_models_own_screen(backend, make_screen):
    own, forced = own_and_forced(make_screen)
    llm = stub(*screen_script(own, release=False), forced=[forced])
    screener.screen_application(APP, None, llm)
    assert application(backend)["screen"]["score"] == 20.0
    calls = [s["detail"] for s in steps(backend) if s["kind"] == "tool_call"]
    assert any(c.startswith("submit_screen (checked) {") for c in calls)
    assert llm.forced == [forced]


def test_a_server_that_rejects_the_schema_falls_back_to_the_models_screen(
    backend, forcing, make_screen
):
    own, _ = own_and_forced(make_screen)
    forced = [RuntimeError("response_format is not supported")]
    llm = stub(*screen_script(own, release=False), forced=forced)
    report = screener.screen_application(APP, None, llm)
    assert report.startswith("APP-5001: reject, 20.0, waiting for sign-off")
    assert application(backend)["attempts"] == 0
    calls = [s["detail"] for s in steps(backend) if s["kind"] == "tool_call"]
    assert any(c.startswith("submit_screen (checked) {") for c in calls)


def test_a_malformed_call_gets_the_error_and_an_example_without_the_arguments(
    backend, make_screen
):
    bad = {"ratings": {"C1": {"rating": 9, "evidence": "SENTINEL-EVIDENCE"}}}
    good = make_screen()["ratings"]
    replies = [
        tool_call("calculate_score", bad, "1"),
        tool_call("calculate_score", {"ratings": good}, "2"),
        AIMessage(content="Done."),
    ]
    screener.screen_application(APP, None, stub(*replies))
    first, second = results(backend)[:2]
    assert first.startswith("Malformed call to calculate_score: ")
    assert "ratings.C1.rating: " in first
    assert "ratings.C2: Field required" in first
    assert "A correct call looks like: " in first
    assert "SENTINEL-EVIDENCE" not in first
    assert json.loads(second) == {"score": 60.0}


def test_a_refused_screen_gets_the_backends_message_and_an_example(
    backend, make_screen
):
    replies = [
        counting(),
        tool_call("submit_screen", make_screen("reject", k4="fail"), "1"),
        tool_call("submit_screen", make_screen("reject"), "2"),
        AIMessage(content="Rejected."),
    ]
    screener.screen_application(APP, None, stub(*replies))
    first = results(backend)[1]
    assert first.startswith("Refused (422): ")
    assert "A correct call looks like: " in first
    assert application(backend)["status"] == "waiting_for_sign_off"


def test_the_same_refusal_twice_ends_the_attempt(backend, make_screen):
    refused = tool_call("submit_screen", make_screen("reject", k4="fail"))
    replies = [refused, tool_call("submit_screen", refused.tool_calls[0]["args"], "2")]
    report = screener.screen_application(APP, None, stub(*replies))
    body = application(backend)
    assert (body["status"], body["attempts"]) == ("waiting", 1)
    assert "twice in a row" in steps(backend)[-1]["detail"]
    assert steps(backend)[-1]["kind"] == "error"
    assert results(backend)[-1].startswith("Refused (422)")
    assert report.startswith("APP-5001: back in the queue (attempt 1 of 2): ")


def test_a_screener_that_never_submits_hits_the_step_limit(backend):
    forever = (tool_call("get_screening_input", call_id=str(i)) for i in count())
    llm = stub()
    llm.messages = forever
    screener.screen_application("APP-5002", None, llm)
    body = backend.get("/api/applications/APP-5002").json()
    assert (body["status"], body["attempts"]) == ("waiting", 1)
    last = backend.get("/api/applications/APP-5002/steps").json()[-1]
    assert last["kind"] == "error"
    assert "Recursion limit of 60" in last["detail"]


def test_a_model_that_raises_is_caught_and_the_application_goes_back(backend):
    report = screener.screen_application(APP, None, FailingModel(messages=iter([])))
    assert application(backend)["status"] == "waiting"
    assert steps(backend)[-1]["detail"] == "The run failed: The model timed out"
    assert report == (
        "APP-5001: back in the queue (attempt 1 of 2): "
        "The run failed: The model timed out"
    )
    again = screener.screen_application(APP, None, FailingModel(messages=iter([])))
    assert application(backend)["status"] == "left_for_recruiter"
    assert again.startswith("APP-5001: left for a recruiter after 2 failed attempts: ")


def test_a_failure_after_the_screen_was_accepted_leaves_the_screen(
    backend, make_screen
):
    def script():
        yield counting()
        yield tool_call("submit_screen", make_screen())
        raise RuntimeError("The model timed out")

    report = screener.screen_application(
        APP, None, stub(*[]).model_copy(update={"messages": script()})
    )
    body = application(backend)
    assert (body["status"], body["attempts"]) == ("in_progress", 0)
    assert not [s for s in steps(backend) if s["kind"] == "error"]
    assert report.startswith("APP-5001: approve, 60.0, not released.")


def test_a_refused_start_records_nothing_and_says_why(backend):
    backend.post(f"{BASE}/start", json={"thread_id": "t0"})
    before = steps(backend)
    report = screener.screen_application(APP, None, stub())
    assert report.startswith("APP-5001: could not start: ")
    assert steps(backend) == before


def test_an_unknown_tool_is_fed_back_too(backend):
    replies = [tool_call("get_rubric"), AIMessage(content="Done.")]
    screener.screen_application(APP, None, stub(*replies))
    assert results(backend)[0] == (
        "Malformed call to get_rubric: there is no such tool; the tools are "
        "get_screening_input, get_candidate_history, read_sections, calculate_months, "
        "calculate_score, submit_screen, release_decision"
    )


def test_a_models_list_that_cannot_be_fetched_gives_a_checked_screen(
    backend, make_screen, monkeypatch
):
    def down():
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(models, "openrouter_models", down)
    llm = stub(*screen_script(make_screen()), forced=[])
    report = screener.screen_application(APP, None, llm)
    assert report.startswith("APP-5001: approve, 60.0, released.")
    assert application(backend)["attempts"] == 0
    calls = [s["detail"] for s in steps(backend) if s["kind"] == "tool_call"]
    assert any(c.startswith("submit_screen (checked) {") for c in calls)


def test_a_backend_error_failing_the_application_is_tried_twice_then_reported(
    backend, monkeypatch
):
    tries = []

    def down(application_id, error):
        tries.append(application_id)
        raise RuntimeError("The backend went away")

    monkeypatch.setattr(api, "fail_screening", down)
    report = screener.screen_application(APP, None, FailingModel(messages=iter([])))
    assert (
        report == "APP-5001: the outcome could not be recorded: The backend went away"
    )
    assert tries == [APP, APP]
    assert application(backend)["status"] == "in_progress"


def test_a_backend_error_reading_a_decided_record_returns_a_line(
    backend, make_screen, monkeypatch
):
    def down(application_id):
        raise api.Refused(500, "Internal Server Error")

    monkeypatch.setattr(api, "get_application", down)
    report = screener.screen_application(APP, None, stub(*screen_script(make_screen())))
    assert report == (
        "APP-5001: the outcome could not be recorded: "
        "Refused (500): Internal Server Error"
    )


def test_a_backend_error_recording_the_repeated_failure_returns_a_line(
    backend, make_screen, monkeypatch
):
    real = api.record_step
    seen = []

    def down(application_id, step):
        seen.append(step["detail"])
        if step["detail"].startswith("Refused (422)") and len(seen) > 3:
            raise RuntimeError("The backend went away")
        return real(application_id, step)

    refused = tool_call("submit_screen", make_screen("reject", k4="fail"))
    replies = [refused, tool_call("submit_screen", refused.tool_calls[0]["args"], "2")]
    monkeypatch.setattr(api, "record_step", down)
    report = screener.screen_application(APP, None, stub(*replies))
    assert report == (
        "APP-5001: back in the queue (attempt 1 of 2): "
        "The run failed: The backend went away"
    )
    assert application(backend)["status"] == "waiting"


def test_a_backend_error_recording_a_step_fails_the_attempt_not_the_run(
    backend, monkeypatch
):
    def down(application_id, step):
        raise RuntimeError("The backend went away")

    monkeypatch.setattr(api, "record_step", down)
    report = screener.screen_application(APP, None, stub(AIMessage(content="Done.")))
    assert report == (
        "APP-5001: back in the queue (attempt 1 of 2): "
        "The run failed: The backend went away"
    )


def test_a_backend_that_cannot_be_reached_at_the_start_returns_a_line(
    backend, monkeypatch
):
    def down(application_id, thread_id):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(api, "start_screening", down)
    report = screener.screen_application(APP, None, stub())
    assert report == "APP-5001: could not start: no route"


def test_a_run_start_that_is_refused_says_why(backend):
    report = screener.screen_application(APP, "no-such-run", stub())
    assert report == "APP-5001: could not start: No run no-such-run"


def test_a_refused_tool_call_reaches_the_model_as_text_not_an_exception(
    backend, make_screen
):
    llm = stub(
        tool_call("submit_screen", make_screen("reject", k4="fail")),
        AIMessage(content="Done."),
    )
    screener.screen_application(APP, None, llm)
    told = llm.calls[1][-1].content
    assert told.startswith("Refused (422): ")
    assert told.endswith(tools.TOOL_EXAMPLES["submit_screen"])


def test_a_k1_that_differs_from_the_count_is_refused_and_corrected(
    backend, make_screen
):
    wrong = make_screen("reject")
    wrong["knockouts"]["K1"] = "fail"
    replies = [
        counting(),
        tool_call("submit_screen", wrong, "1"),
        tool_call("submit_screen", make_screen(), "2"),
        AIMessage(content="Approved."),
    ]
    screener.screen_application(APP, None, stub(*replies))
    refused = results(backend)[1]
    assert refused.startswith(
        "Refused (422): K1 is pass from the months count, not fail"
    )
    assert application(backend)["screen"]["knockouts"]["K1"] == "pass"


def test_a_malformed_role_gets_the_error_and_an_example(backend, make_screen):
    bad = tool_call("calculate_months", {"roles": [{"title": "Engineer"}]}, "bad")
    replies = [bad, *screen_script(make_screen())]
    report = screener.screen_application(APP, None, stub(*replies))
    first = results(backend)[0]
    assert first.startswith("Malformed call to calculate_months: ")
    assert first.endswith(tools.TOOL_EXAMPLES["calculate_months"])
    assert report.startswith("APP-5001: approve, 60.0, released.")


def test_the_same_malformed_count_twice_ends_the_attempt(backend):
    bad = {"roles": [{"title": "Engineer"}]}
    replies = [
        tool_call("calculate_months", bad, "1"),
        tool_call("calculate_months", bad, "2"),
    ]
    report = screener.screen_application(APP, None, stub(*replies))
    body = application(backend)
    assert (body["status"], body["attempts"]) == ("waiting", 1)
    assert report.startswith("APP-5001: back in the queue (attempt 1 of 2): ")


def test_a_count_with_the_backend_down_fails_the_attempt(backend, monkeypatch):
    def down(application_id, roles):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(api, "calculate_months", down)
    report = screener.screen_application(APP, None, stub(counting()))
    assert application(backend)["status"] == "waiting"
    assert report == (
        "APP-5001: back in the queue (attempt 1 of 2): The run failed: no route"
    )
