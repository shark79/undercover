import os
import re
from contextlib import nullcontext

import pytest
from langchain_core.callbacks import BaseCallbackHandler

from agent import api, models, screener, tracing
from agent.tests.stubs import screen_script, stub

APP = "APP-5001"
# Its own list, never the fixture's, so dropping a name from the fixture fails here.
EXPORTED = (
    "DATABASE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "OPENROUTER_API_KEY",
    "MODEL_BASE_URL",
    "MODEL_API_KEY",
)


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    return client


@pytest.fixture(scope="module")
def exported():
    """Export every live key before the autouse fixture runs, as a shell might."""
    with pytest.MonkeyPatch.context() as patch:
        for name in EXPORTED:
            patch.setenv(name, "live-value")
        yield


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")


class Recorder(BaseCallbackHandler):
    def __init__(self):
        self.metadata = []

    def on_chat_model_start(self, serialized, messages, *, metadata=None, **_):
        self.metadata.append(metadata or {})


def langfuse_is_down(*_, **__):
    raise RuntimeError("Langfuse is down")


class Raising(BaseCallbackHandler):
    on_chain_start = on_chain_end = on_chain_error = langfuse_is_down
    on_chat_model_start = on_llm_end = on_llm_error = langfuse_is_down
    on_tool_start = on_tool_end = on_tool_error = langfuse_is_down


def thread_of(backend):
    steps = backend.get(f"/api/applications/{APP}/steps").json()
    found = re.search(r"thread (\w+)", steps[0]["detail"])
    assert found
    return found.group(1)


def test_without_langfuse_keys_nothing_is_traced():
    assert tracing.traced(APP, "t0", None) == {}


def test_one_key_alone_traces_nothing(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    assert tracing.traced(APP, "t0", None) == {}


def test_every_model_call_carries_the_application_and_thread_session(
    backend, keys, monkeypatch, make_screen
):
    recorder = Recorder()
    monkeypatch.setattr(tracing, "CallbackHandler", lambda: recorder)
    screener.screen_application(APP, None, stub(*screen_script(make_screen())))
    session = f"{APP}-{thread_of(backend)}"
    assert len(recorder.metadata) >= 6
    assert {m["langfuse_session_id"] for m in recorder.metadata} == {session}
    assert recorder.metadata[0]["langfuse_trace_name"] == f"screen {APP}"


def test_a_runs_screens_are_tagged_with_the_run(
    backend, keys, monkeypatch, make_screen
):
    recorder = Recorder()
    monkeypatch.setattr(tracing, "CallbackHandler", lambda: recorder)
    run_id = backend.post("/api/runs", json={"cap": 1}).json()["run_id"]
    screener.screen_application(APP, run_id, stub(*screen_script(make_screen())))
    session = f"{APP}-{thread_of(backend)}"
    assert {m["langfuse_session_id"] for m in recorder.metadata} == {session}
    assert all(m["langfuse_tags"] == [run_id] for m in recorder.metadata)


def test_a_screen_alone_has_no_tags(keys, monkeypatch):
    monkeypatch.setattr(tracing, "CallbackHandler", Recorder)
    assert "langfuse_tags" not in (
        tracing.traced(APP, "t0", None).get("metadata") or {}
    )


def test_a_callback_that_raises_does_not_stop_the_screen(
    backend, keys, monkeypatch, make_screen
):
    monkeypatch.setattr(tracing, "CallbackHandler", Raising)
    report = screener.screen_application(APP, None, stub(*screen_script(make_screen())))
    assert report.startswith(f"{APP}: approve, 60.0")
    assert backend.get(f"/api/applications/{APP}").json()["screen"] is not None


def test_exported_keys_never_reach_a_test(exported):
    assert tracing.traced(APP, "t0", None) == {}
    for name in EXPORTED:
        assert name not in os.environ
    with pytest.raises(KeyError, match="OPENROUTER_API_KEY"):
        models.model()
