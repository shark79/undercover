from contextlib import nullcontext

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import SecretStr

from agent import __main__ as cli
from agent import main


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


class FailingModel(StubModel):
    def _generate(self, *args, **kwargs):
        raise RuntimeError("The model timed out")


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(main, "backend", lambda: nullcontext(client))
    monkeypatch.setattr(cli, "backend", lambda: nullcontext(client))
    return client


def tool_call(name, args=None, call_id="1"):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args or {}, "id": call_id}]
    )


def stub(*replies):
    return StubModel(messages=iter(replies))


def screen_script(screen, rationale="Approved on C1 and C3."):
    return [
        tool_call("get_screening_input", call_id="1"),
        tool_call("get_candidate_history", call_id="2"),
        tool_call("get_rubric", call_id="3"),
        tool_call("get_job_description", call_id="4"),
        tool_call(
            "calculate_score",
            {"ratings": {f"C{i}": 3 for i in range(1, 9)}},
            call_id="5",
        ),
        tool_call("submit_screen", screen, call_id="6"),
        tool_call("release_decision", call_id="7"),
        AIMessage(content=rationale),
    ]


def test_full_screen(backend, make_screen):
    reply = main.run("APP-5001", "t1", stub(*screen_script(make_screen("approve"))))
    assert reply == "Approved on C1 and C3."
    body = backend.get("/api/applications/APP-5001").json()
    assert body["status"] == "decided"
    assert body["screen"]["score"] == 60.0
    assert body["released_at"]
    kinds = [s["kind"] for s in backend.get("/api/applications/APP-5001/steps").json()]
    assert kinds[0] == "start"
    assert kinds.count("tool_call") == 7
    assert kinds.count("tool_result") == 7
    assert kinds[-1] == "reply"


def test_release_is_blocked_before_sign_off(backend, make_screen):
    main.run("APP-5001", "t1", stub(*screen_script(make_screen("reject"))))
    body = backend.get("/api/applications/APP-5001").json()
    assert body["status"] == "waiting_for_sign_off"
    assert body["released_at"] is None
    results = [
        s["detail"]
        for s in backend.get("/api/applications/APP-5001/steps").json()
        if s["kind"] == "tool_result"
    ]
    assert results[-1].startswith("Refused (409)")


def test_a_refused_screen_reaches_the_model(backend, make_screen):
    replies = [
        tool_call("submit_screen", make_screen("reject", k4="fail"), "1"),
        tool_call("submit_screen", make_screen("reject"), "2"),
        AIMessage(content="Rejected."),
    ]
    main.run("APP-5001", "t1", stub(*replies))
    steps = backend.get("/api/applications/APP-5001/steps").json()
    assert "Refused (422)" in steps[2]["detail"]
    body = backend.get("/api/applications/APP-5001").json()
    assert body["status"] == "waiting_for_sign_off"


def test_a_failed_run_goes_back_to_waiting(backend):
    with pytest.raises(RuntimeError):
        main.run("APP-5001", "t1", FailingModel(messages=iter([])))
    assert backend.get("/api/applications/APP-5001").json()["status"] == "waiting"
    last = backend.get("/api/applications/APP-5001/steps").json()[-1]
    assert last["kind"] == "error"
    assert "The model timed out" in last["detail"]


def test_a_run_with_no_screen_goes_back_to_waiting(backend):
    main.run("APP-5001", "t1", stub(AIMessage(content="I am done.")))
    assert backend.get("/api/applications/APP-5001").json()["status"] == "waiting"
    last = backend.get("/api/applications/APP-5001/steps").json()[-1]
    assert (last["kind"], last["detail"]) == ("error", main.NO_SCREEN)


def test_cli_works_the_waiting_queue_in_order(backend, monkeypatch, capsys):
    backend.post("/api/applications/APP-5002/start", json={"thread_id": "t0"})
    seen = []

    def fake_run(application_id, thread_id):
        seen.append(application_id)
        if application_id == "APP-5003":
            raise RuntimeError("boom")

    monkeypatch.setattr(cli, "run", fake_run)
    cli.main([])
    queue = [a["application_id"] for a in backend.get("/api/applications").json()]
    assert seen == [a for a in queue if a != "APP-5002"]
    out = capsys.readouterr().out
    assert "APP-5003: failed, boom" in out
    assert "APP-5001: waiting, no screen" in out


def test_cli_works_one_application(backend, monkeypatch, make_screen, capsys):
    def fake_run(application_id, thread_id):
        main.run(application_id, thread_id, stub(*screen_script(make_screen())))

    monkeypatch.setattr(cli, "run", fake_run)
    cli.main(["APP-5004"])
    out = capsys.readouterr().out
    assert out.startswith("APP-5004: approve, 60.0, decided")


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "openai/gpt-6-luna"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"
    assert main.model().request_timeout == main.MODEL_TIMEOUT_SECONDS


def test_model_base_url(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-openrouter-key")
    monkeypatch.setenv("MODEL_API_KEY", "")
    monkeypatch.setenv("MODEL_NAME", "qwen3.5:4b")
    monkeypatch.setenv("MODEL_BASE_URL", "http://localhost:11434/v1")
    llm = main.model()
    assert llm.model_name == "qwen3.5:4b"
    assert llm.openai_api_base == "http://localhost:11434/v1"
    assert isinstance(llm.openai_api_key, SecretStr)
    assert llm.openai_api_key.get_secret_value() == "none"


def test_submit_screen_takes_the_fields_directly():
    tool = next(t for t in main.tools_for("APP-5001") if t.name == "submit_screen")
    fields = set(convert_to_openai_tool(tool)["function"]["parameters"]["properties"])
    assert fields == {
        "knockouts",
        "ratings",
        "hold_reasons",
        "decision",
        "reference",
        "rationale",
    }
