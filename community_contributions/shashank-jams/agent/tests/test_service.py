"""The agent's service: it starts dispatches one at a time and resumes sign-offs."""

import threading
import time
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agent import api, dispatcher, screener, service
from backend import db


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    return client


@pytest.fixture
def empty_queue(backend):
    """Leave nothing to screen, so a real dispatch makes no model call."""
    with db.connection() as conn:
        db.write(conn, "UPDATE applications SET status = 'decided'")


@pytest.fixture
def agent():
    with TestClient(service.app) as test_client:
        yield test_client


def start(agent, at_once=3):
    return agent.post("/api/dispatches", json={"at_once": at_once})


def wait_idle():
    """Wait for the dispatch thread to end and clear the busy flag."""
    deadline = time.monotonic() + 10
    while service.running.locked():
        assert time.monotonic() < deadline, "the busy flag was never cleared"
        time.sleep(0.01)


def runs(backend):
    with db.reader() as conn:
        return db.all_rows(conn, "SELECT run_id, status, at_once FROM runs")


def test_a_second_dispatch_is_refused_with_409_while_one_runs(agent, monkeypatch):
    release, started = threading.Event(), threading.Event()

    def slow(at_once, llm=None, skip=()):
        started.set()
        release.wait(10)
        return {}

    monkeypatch.setattr(dispatcher, "run_dispatch", slow)
    assert start(agent).status_code == 202
    assert started.wait(10)
    refused = start(agent)
    assert refused.status_code == 409
    assert "already running" in refused.json()["detail"]
    release.set()
    wait_idle()
    assert start(agent).status_code == 202
    wait_idle()


@pytest.mark.parametrize("at_once", [0, 26, -1])
def test_the_service_refuses_n_outside_1_to_25(agent, at_once):
    assert start(agent, at_once).status_code == 422
    assert not service.running.locked()


def test_a_start_without_n_is_refused(agent):
    assert agent.post("/api/dispatches", json={}).status_code == 422


def test_an_accepted_start_runs_a_dispatch_with_n_and_the_resuming_set(
    agent, monkeypatch
):
    seen = []
    monkeypatch.setattr(
        dispatcher,
        "run_dispatch",
        lambda at_once, llm=None, skip=(): seen.append((at_once, skip)),
    )
    assert start(agent, 7).status_code == 202
    wait_idle()
    assert seen == [(7, service.resuming)]


def test_a_run_left_running_is_stopped_when_the_next_start_is_accepted(
    agent, backend, empty_queue
):
    left = backend.post(
        "/api/runs",
        json={
            "kind": "dispatch",
            "at_once": 2,
            "set": None,
            "tiny": None,
            "model": "m",
            "effort": "low",
        },
    ).json()
    assert start(agent, 4).status_code == 202
    wait_idle()
    by_id = {r["run_id"]: r for r in runs(backend)}
    assert by_id[left["run_id"]]["status"] == "stopped"
    (new,) = [r for r in by_id.values() if r["run_id"] != left["run_id"]]
    assert (new["status"], new["at_once"]) == ("finished", 4)


@pytest.mark.parametrize("broken", ["stop_running_runs", "start_run", "finish_run"])
def test_an_error_on_the_api_path_clears_the_busy_flag(
    agent, backend, empty_queue, monkeypatch, broken
):
    def fail(*args, **kwargs):
        raise RuntimeError("The backend is down")

    with monkeypatch.context() as broken_api:
        broken_api.setattr(api, broken, fail)
        assert start(agent).status_code == 202
        wait_idle()
    assert start(agent).status_code == 202
    wait_idle()


def test_a_thread_that_cannot_start_frees_the_busy_flag(agent, monkeypatch):
    """Only the service's thread fails: the patch rebinds the service's name only."""

    class Unstartable(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")

    monkeypatch.setattr(service, "threading", SimpleNamespace(Thread=Unstartable))
    with pytest.raises(RuntimeError, match="can't start new thread"):
        start(agent)
    assert not service.running.locked()


def test_an_error_in_the_dispatch_itself_clears_the_busy_flag(
    agent, backend, empty_queue, monkeypatch
):
    def fail(*args, **kwargs):
        raise RuntimeError("The graph broke")

    monkeypatch.setattr(dispatcher, "dispatch", fail)
    assert start(agent).status_code == 202
    wait_idle()
    (only,) = runs(backend)
    assert only["status"] == "finished"  # run_dispatch finishes the run it started
    assert start(agent).status_code == 202
    wait_idle()


def test_a_resume_is_listed_while_it_runs_and_removed_after(monkeypatch):
    seen = []

    def resume(application_id):
        seen.append(set(service.resuming))
        return "resumed"

    monkeypatch.setattr(screener, "resume_if_paused", resume)
    service.resume_and_log("APP-5001")
    assert seen == [{"APP-5001"}]
    assert not service.resuming


def test_a_resume_that_fails_is_removed_from_the_set(monkeypatch):
    def resume(application_id):
        raise RuntimeError("Supabase is down")

    monkeypatch.setattr(screener, "resume_if_paused", resume)
    with pytest.raises(RuntimeError):
        service.resume_and_log("APP-5001")
    assert not service.resuming


def start_evaluation(agent, **over):
    body = {"at_once": 4, "set": "held_out", "tiny": True, **over}
    return agent.post("/api/evaluations", json=body)


def test_an_accepted_evaluation_runs_with_its_set_tiny_and_n_then_records_it(
    agent, monkeypatch
):
    seen = []

    def run_evaluation(set_name, tiny, at_once, llm=None):
        seen.append(("run", set_name, tiny, at_once))
        return {"run_id": "r1", "number": 3, "summary": "s"}

    monkeypatch.setattr(dispatcher, "run_evaluation", run_evaluation)
    monkeypatch.setattr(
        service.experiments,
        "record_experiment",
        lambda run: seen.append(("record", run["run_id"])),
    )
    answer = start_evaluation(agent)
    assert answer.status_code == 202
    assert answer.json() == {"at_once": 4, "set": "held_out", "tiny": True}
    wait_idle()
    assert seen == [("run", "held_out", True, 4), ("record", "r1")]


def test_a_dispatch_and_an_evaluation_share_one_busy_lock(agent, monkeypatch):
    release, started = threading.Event(), threading.Event()

    def slow(*args, **kwargs):
        started.set()
        release.wait(10)
        return {}

    monkeypatch.setattr(dispatcher, "run_evaluation", slow)
    monkeypatch.setattr(service.experiments, "record_experiment", lambda run: None)
    assert start_evaluation(agent).status_code == 202
    assert started.wait(10)
    for refused in (start(agent), start_evaluation(agent)):
        assert refused.status_code == 409
        assert "already running" in refused.json()["detail"]
    release.set()
    wait_idle()
    monkeypatch.setattr(dispatcher, "run_dispatch", lambda *a, **k: {})
    assert start(agent).status_code == 202
    wait_idle()


@pytest.mark.parametrize("over", [{"at_once": 0}, {"at_once": 26}, {"set": "nope"}])
def test_the_service_refuses_a_bad_evaluation_start(agent, over):
    assert start_evaluation(agent, **over).status_code == 422
    assert not service.running.locked()


@pytest.mark.parametrize("broken", ["run_evaluation", "record_experiment"])
def test_an_error_in_an_evaluation_clears_the_busy_flag(agent, monkeypatch, broken):
    def fail(*args, **kwargs):
        raise RuntimeError("it broke")

    monkeypatch.setattr(
        dispatcher, "run_evaluation", lambda *a, **k: {"run_id": "r", "number": 1}
    )
    monkeypatch.setattr(service.experiments, "record_experiment", lambda run: None)
    if broken == "run_evaluation":
        monkeypatch.setattr(dispatcher, "run_evaluation", fail)
    else:
        monkeypatch.setattr(service.experiments, "record_experiment", fail)
    assert start_evaluation(agent).status_code == 202
    wait_idle()
    monkeypatch.setattr(dispatcher, "run_evaluation", lambda *a, **k: {})
    monkeypatch.setattr(service.experiments, "record_experiment", lambda run: None)
    assert start_evaluation(agent).status_code == 202
    wait_idle()


def test_a_real_evaluation_on_an_empty_service_stops_a_left_run_and_finishes(
    agent, backend, monkeypatch
):
    """With no model call: every copy is already decided, so nothing is screened."""
    monkeypatch.setattr(dispatcher, "dispatch", lambda *a, **k: [])
    left = backend.post(
        "/api/runs",
        json={
            "kind": "dispatch",
            "at_once": 2,
            "set": None,
            "tiny": None,
            "model": "m",
            "effort": "low",
        },
    ).json()
    assert start_evaluation(agent).status_code == 202
    wait_idle()
    by_id = {r["run_id"]: r for r in runs(backend)}
    assert by_id[left["run_id"]]["status"] == "stopped"
    (new,) = [r for r in by_id.values() if r["run_id"] != left["run_id"]]
    assert (new["status"], new["at_once"]) == ("finished", 4)
