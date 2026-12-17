"""The dispatcher: a run's applications worked up to N at once."""

import logging
import threading
import time
from contextlib import nullcontext
from typing import TypedDict

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agent import api, checkpoints, dispatcher, graph, screener
from agent.tests.stubs import by_application, counting, screen_script, tool_call
from backend import db

IDS = [f"APP-50{n:02d}" for n in range(1, 7)]


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.setattr(dispatcher, "INTERVAL", 0.001)
    monkeypatch.setattr(dispatcher, "JITTER", False)
    return client


@pytest.fixture(autouse=True)
def queue_of_six(backend):
    """Leave only the first six applications waiting."""
    kept = ", ".join(f"'{i}'" for i in IDS)
    with db.connection() as conn:
        db.write(
            conn,
            "UPDATE applications SET status = 'decided'"  # noqa: S608
            f" WHERE application_id NOT IN ({kept})",
        )


def application(backend, application_id):
    return backend.get(f"/api/applications/{application_id}").json()


def kinds(backend, application_id):
    steps = backend.get(f"/api/applications/{application_id}/steps").json()
    return [s["kind"] for s in steps]


def rows(sql):
    with db.reader() as conn:
        return db.all_rows(conn, sql)


def scripts(make_screen, **special):
    """A full approve for each application, except the scripts given."""
    return {
        i: special.get(i.replace("-", "_")) or screen_script(make_screen()) for i in IDS
    }


def limited(times):
    return [ModelRateLimitError("429 Too Many Requests")] * times


def run(at_once, model):
    return dispatcher.run_dispatch(at_once, model)


def parked(application_id):
    (row,) = rows(
        f"SELECT parked FROM applications WHERE application_id = '{application_id}'"  # noqa: S608
    )
    return row["parked"]


def screens():
    return [r["application_id"] for r in rows("SELECT application_id FROM screens")]


@pytest.mark.parametrize("at_once", [1, 3])
def test_a_dispatch_screens_each_application_once_and_never_exceeds_n(
    backend, make_screen, at_once
):
    inside, peak, busy = [0], [0], [0]
    lock = threading.Lock()

    def hook(_):
        queue = backend.get("/api/applications").json()
        unscreened = [
            a for a in queue if a["status"] == "in_progress" and a["decision"] is None
        ]
        with lock:
            inside[0] += 1
            peak[0] = max(peak[0], inside[0])
            busy[0] = max(busy[0], len(unscreened))
        time.sleep(0.02)
        with lock:
            inside[0] -= 1

    finished = run(at_once, by_application(scripts(make_screen), hook))
    assert peak[0] == at_once
    assert busy[0] <= at_once
    threads = set()
    for i in IDS:
        body = application(backend, i)
        assert (body["status"], body["attempts"]) == ("decided", 0)
        assert body["run_id"] == finished["run_id"]
        assert kinds(backend, i).count("start") == 1
        threads.add(body["thread_id"])
    assert len(threads) == 6
    assert sorted(screens()) == IDS
    assert finished["status"] == "finished"
    assert finished["summary"] == "Approved 6, rejected 0, held 0."
    assert len(finished["applications"]) == 6
    assert finished["cost"] > 0


def test_a_rate_limit_then_success_carries_on_as_the_same_attempt(backend, make_screen):
    model = by_application(
        scripts(make_screen, APP_5002=[*limited(1), *screen_script(make_screen())])
    )
    run(1, model)
    body = application(backend, "APP-5002")
    assert (body["status"], body["attempts"]) == ("decided", 0)
    assert kinds(backend, "APP-5002").count("start") == 1
    assert "error" not in kinds(backend, "APP-5002")
    assert "parked" not in kinds(backend, "APP-5002")
    assert screens().count("APP-5002") == 1
    assert {application(backend, i)["status"] for i in IDS} == {"decided"}


def test_a_timeout_is_retried_like_a_rate_limit(backend, make_screen):
    wait = [ModelTimeoutError("timed out"), *screen_script(make_screen())]
    run(3, by_application(scripts(make_screen, APP_5003=wait)))
    assert application(backend, "APP-5003")["status"] == "decided"
    assert application(backend, "APP-5003")["attempts"] == 0


def test_a_rate_limit_on_a_carry_on_reaches_the_retry_policy_too(backend, make_screen):
    old = backend.post(
        "/api/runs",
        json={
            "kind": "dispatch",
            "at_once": 3,
            "set": None,
            "tiny": None,
            "model": "m",
            "effort": "low",
        },
    ).json()["run_id"]

    def until_counted():
        yield tool_call("get_screening_input", call_id="1")
        yield counting()
        raise KeyboardInterrupt

    killed = by_application({"APP-5002": until_counted()})
    with pytest.raises(KeyboardInterrupt):
        screener.screen_application("APP-5002", old, killed)
    before = application(backend, "APP-5002")
    assert before["status"] == "in_progress"
    rest = screen_script(make_screen())[3:]
    model = by_application(scripts(make_screen, APP_5002=[*limited(2), *rest]))
    run(3, model)
    after = application(backend, "APP-5002")
    assert (after["status"], after["attempts"]) == ("decided", 0)
    assert after["thread_id"] == before["thread_id"]
    assert kinds(backend, "APP-5002").count("start") == 1


def test_a_rate_limit_that_never_stops_parks_the_application_and_the_rest_finish(
    backend, make_screen
):
    model = by_application(scripts(make_screen, APP_5002=limited(3)))
    first = run(3, model)
    body = application(backend, "APP-5002")
    assert (body["status"], body["attempts"]) == ("in_progress", 0)
    assert parked("APP-5002") == 1
    assert "parked" in kinds(backend, "APP-5002")
    others = [i for i in IDS if i != "APP-5002"]
    assert {application(backend, i)["status"] for i in others} == {"decided"}
    assert first["summary"] == (
        "Approved 5, rejected 0, held 0. Still in progress: APP-5002."
    )
    second = run(3, by_application({"APP-5002": iter(screen_script(make_screen()))}))
    again = application(backend, "APP-5002")
    assert (again["status"], again["attempts"]) == ("decided", 0)
    assert (again["thread_id"], again["run_id"]) == (
        body["thread_id"],
        second["run_id"],
    )
    assert kinds(backend, "APP-5002").count("start") == 1
    assert "carry_on" in kinds(backend, "APP-5002")
    assert parked("APP-5002") == 0
    assert backend.get(f"/api/runs/{first['run_id']}").json()["status"] == "finished"


@pytest.mark.parametrize(("raised", "handled"), [(2, False), (3, True)])
def test_the_error_handler_runs_only_after_the_retries_run_out(
    backend, make_screen, new_run, raised, handled
):
    script = [*limited(raised), *screen_script(make_screen())]
    model = by_application(scripts(make_screen, APP_5002=script))
    lines = dispatcher.dispatch(new_run(3), 3, model)
    reached = [line for line in lines if "still in progress after retries" in line]
    assert bool(reached) is handled
    assert ("parked" in kinds(backend, "APP-5002")) is handled


def test_at_n_1_a_rate_limited_first_application_is_parked_and_the_rest_screened(
    backend, make_screen
):
    run(1, by_application(scripts(make_screen, APP_5001=limited(3))))
    assert application(backend, "APP-5001")["status"] == "in_progress"
    assert parked("APP-5001") == 1
    rest = [i for i in IDS if i != "APP-5001"]
    assert {application(backend, i)["status"] for i in rest} == {"decided"}


def test_another_error_once_is_tried_again_in_the_same_dispatch(backend, make_screen):
    broken = [RuntimeError("boom"), *screen_script(make_screen())]
    run(3, by_application(scripts(make_screen, APP_5002=broken)))
    body = application(backend, "APP-5002")
    assert (body["status"], body["attempts"]) == ("decided", 1)
    assert kinds(backend, "APP-5002").count("start") == 2
    assert kinds(backend, "APP-5002").count("error") == 1
    assert {application(backend, i)["status"] for i in IDS} == {"decided"}


def test_another_error_twice_leaves_it_for_a_recruiter(backend, make_screen):
    broken = [RuntimeError("boom"), RuntimeError("boom again")]
    finished = run(3, by_application(scripts(make_screen, APP_5002=broken)))
    body = application(backend, "APP-5002")
    assert (body["status"], body["attempts"]) == ("left_for_recruiter", 2)
    others = [i for i in IDS if i != "APP-5002"]
    assert {application(backend, i)["status"] for i in others} == {"decided"}
    assert "Left for a recruiter: APP-5002." in finished["summary"]


def test_a_start_refused_with_409_is_not_tried_again(backend, make_screen, monkeypatch):
    real = api.start_run_screening
    starts = []

    def refused(run_id, application_id, thread_id):
        if application_id == "APP-5002":
            starts.append(application_id)
            raise api.Refused(409, "another process got there first")
        return real(run_id, application_id, thread_id)

    monkeypatch.setattr(api, "start_run_screening", refused)
    run(3, by_application(scripts(make_screen)))
    assert starts == ["APP-5002"]
    body = application(backend, "APP-5002")
    assert (body["status"], body["attempts"]) == ("waiting", 0)
    others = [i for i in IDS if i != "APP-5002"]
    assert {application(backend, i)["status"] for i in others} == {"decided"}


def test_a_failed_read_in_the_work_node_does_not_stop_the_others(
    backend, make_screen, monkeypatch
):
    real = api.get_application

    def read(application_id):
        if application_id == "APP-5002":
            raise RuntimeError("The backend dropped the read")
        return real(application_id)

    monkeypatch.setattr(api, "get_application", read)
    finished = run(2, by_application(scripts(make_screen)))
    assert finished["status"] == "finished"
    assert application(backend, "APP-5002")["status"] == "waiting"
    others = [i for i in IDS if i != "APP-5002"]
    assert {application(backend, i)["status"] for i in others} == {"decided"}


def test_a_bug_in_work_does_not_stop_the_others(backend, make_screen, monkeypatch):
    real = screener.work

    def work(application_id, run_id, llm=None):
        if application_id == "APP-5003":
            raise ValueError("a bug")
        return real(application_id, run_id, llm)

    monkeypatch.setattr(screener, "work", work)
    run(1, by_application(scripts(make_screen)))
    others = [i for i in IDS if i != "APP-5003"]
    assert {application(backend, i)["status"] for i in others} == {"decided"}
    assert application(backend, "APP-5003")["status"] == "waiting"


def test_a_failed_park_does_not_stop_the_others(backend, make_screen, monkeypatch):
    def down(*_):
        raise api.Refused(500, "backend down")

    monkeypatch.setattr(api, "park_screening", down)
    run(6, by_application(scripts(make_screen, APP_5002=limited(3))))
    others = [i for i in IDS if i != "APP-5002"]
    assert {application(backend, i)["status"] for i in others} == {"decided"}
    assert application(backend, "APP-5002")["status"] == "in_progress"


class FlakyPut(InMemorySaver):
    """A checkpointer that fails one application's first checkpoint write."""

    def __init__(self, application_id):
        super().__init__()
        self.application_id, self.failed = application_id, False

    def put(self, config, checkpoint, metadata, new_versions):
        values = checkpoint["channel_values"]
        if not self.failed and values.get("application_id") == self.application_id:
            self.failed = True
            raise RuntimeError("The checkpoint pool timed out")
        return super().put(config, checkpoint, metadata, new_versions)


def test_a_checkpoint_write_that_fails_mid_screen_fails_one_attempt_only(
    backend, make_screen, monkeypatch
):
    saver = FlakyPut("APP-5002")
    monkeypatch.setattr(checkpoints, "checkpointer", lambda: saver)
    run(3, by_application(scripts(make_screen)))
    assert saver.failed
    body = application(backend, "APP-5002")
    assert (body["status"], body["attempts"]) == ("decided", 1)
    assert {application(backend, i)["status"] for i in IDS} == {"decided"}


@pytest.mark.parametrize("operation", ["record_model_call", "record_work"])
def test_a_failing_record_post_never_stops_a_dispatch(
    backend, make_screen, monkeypatch, caplog, operation
):
    def down(*_, **__):
        raise api.Refused(500, "backend down")

    monkeypatch.setattr(api, operation, down)
    with caplog.at_level(logging.WARNING):
        run(3, by_application(scripts(make_screen)))
    assert {application(backend, i)["status"] for i in IDS} == {"decided"}
    table = "model_calls" if operation == "record_model_call" else "work"
    assert rows(f"SELECT * FROM {table}") == []  # noqa: S608
    assert "backend down" in caplog.text


def test_a_killed_dispatch_is_carried_on_by_the_next_into_its_own_run(
    backend, make_screen
):
    old = backend.post(
        "/api/runs",
        json={
            "kind": "dispatch",
            "at_once": 2,
            "set": None,
            "tiny": None,
            "model": "m",
            "effort": "low",
        },
    ).json()["run_id"]

    def until_counted():
        yield tool_call("get_screening_input", call_id="1")
        yield counting()
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        screener.screen_application(
            "APP-5001", old, by_application({"APP-5001": until_counted()})
        )
    stopped = application(backend, "APP-5001")
    spent = {r["run_id"] for r in rows("SELECT run_id FROM model_calls")}
    assert spent == {old}
    rest = screen_script(make_screen())[3:]
    finished = run(3, by_application(scripts(make_screen, APP_5001=rest)))
    assert backend.get(f"/api/runs/{old}").json()["status"] == "stopped"
    body = application(backend, "APP-5001")
    assert (body["status"], body["attempts"]) == ("decided", 0)
    assert (body["thread_id"], body["run_id"]) == (
        stopped["thread_id"],
        finished["run_id"],
    )
    assert kinds(backend, "APP-5001").count("start") == 1
    after = rows(
        "SELECT run_id FROM model_calls WHERE application_id = 'APP-5001'"
    ) + rows("SELECT run_id FROM work WHERE application_id = 'APP-5001'")
    assert {r["run_id"] for r in after} == {old, finished["run_id"]}
    mine = backend.get(f"/api/runs/{finished['run_id']}").json()
    row = next(a for a in mine["applications"] if a["application_id"] == "APP-5001")
    assert row["cost"] > 0
    assert row["seconds"] > 0


def test_a_screen_alone_in_progress_is_not_carried_on_by_a_dispatch(
    backend, make_screen
):
    killed = by_application({"APP-5001": iter([KeyboardInterrupt()])})
    with pytest.raises(KeyboardInterrupt):
        screener.screen_alone("APP-5001", killed)
    run(3, by_application(scripts(make_screen)))
    body = application(backend, "APP-5001")
    assert (body["status"], body["run_id"]) == ("in_progress", None)
    others = [i for i in IDS if i != "APP-5001"]
    assert {application(backend, i)["status"] for i in others} == {"decided"}


def test_a_rejection_waiting_for_a_sign_off_takes_no_slot_and_is_released_later(
    backend, make_screen
):
    reject = screen_script(make_screen("reject"))
    finished = run(1, by_application(scripts(make_screen, APP_5002=reject)))
    body = application(backend, "APP-5002")
    assert body["status"] == "waiting_for_sign_off"
    assert {application(backend, i)["status"] for i in IDS if i != "APP-5002"} == {
        "decided"
    }
    assert "Waiting for a sign-off: APP-5002." in finished["summary"]
    backend.post("/api/applications/APP-5002/sign-off", json={"recruiter_id": "REC-01"})
    assert "released" in screener.resume_if_paused("APP-5002")
    assert application(backend, "APP-5002")["status"] == "decided"
    assert kinds(backend, "APP-5002").count("release") == 1


def test_the_client_retries_of_a_dispatch_are_recorded_when_it_finishes(
    backend, make_screen
):
    retry = logging.getLogger("openai._base_client")

    def hook(_):
        retry.info("Retrying request in 0.5 seconds (retry 1 of 3)")

    finished = run(2, by_application(scripts(make_screen), hook))
    assert finished["client_retries"] == 6 * len(screen_script(make_screen()))


def test_a_dispatch_finishes_its_run_even_when_the_list_fails(backend, monkeypatch):
    def down(run_id):
        raise api.Refused(500, "backend down")

    monkeypatch.setattr(api, "get_run_work", down)
    with pytest.raises(Exception, match="backend down"):
        run(2, by_application({}))
    assert backend.get("/api/runs/latest-dispatch").json()["status"] == "finished"


def test_a_dispatch_stops_a_run_a_kill_left_running(backend, make_screen):
    run_id = backend.post(
        "/api/runs",
        json={
            "kind": "dispatch",
            "at_once": 1,
            "set": None,
            "tiny": None,
            "model": "m",
            "effort": "low",
        },
    ).json()["run_id"]
    run(1, by_application(scripts(make_screen)))
    assert backend.get(f"/api/runs/{run_id}").json()["status"] == "stopped"


class Watcher(BaseCallbackHandler):
    """Counts the chat model calls and chain starts a config's callbacks see."""

    def __init__(self):
        self.models, self.chains = 0, []

    def on_chat_model_start(self, *args, **kwargs):
        self.models += 1

    def on_chain_start(self, serialized, inputs, **kwargs):
        self.chains.append(kwargs.get("name"))


def test_a_screen_in_a_branch_saves_at_the_root_and_the_dispatchers_callbacks_miss_it(
    backend, make_screen
):
    watcher = Watcher()
    run_id = backend.post(
        "/api/runs",
        json={
            "kind": "dispatch",
            "at_once": 2,
            "set": None,
            "tiny": None,
            "model": "m",
            "effort": "low",
        },
    ).json()["run_id"]
    model = by_application(scripts(make_screen))
    config = {"max_concurrency": 2, "callbacks": [watcher]}
    result = dispatcher.build(model).invoke({"run_id": run_id}, config)  # type: ignore[arg-type]
    assert len(result["results"]) == 6
    assert watcher.models == 0
    assert "agent" not in watcher.chains
    assert "work" in watcher.chains
    thread_id = application(backend, "APP-5001")["thread_id"]
    state = graph.build(None, "").get_state(
        screener.config_for("APP-5001", thread_id, run_id)
    )
    assert state.config.get("configurable", {}).get("checkpoint_ns") == ""
    assert state.values["application_id"] == "APP-5001"
    assert state.next == ()


def test_without_the_fresh_context_the_screen_would_inherit_the_callbacks(
    backend, make_screen
):
    """The library fact the fresh context answers: a graph in a node inherits."""

    class Plain(TypedDict):
        done: bool

    model = by_application(scripts(make_screen))

    def inside(state: Plain):
        screener.screen_application("APP-5001", None, model)
        return {"done": True}

    builder = StateGraph(Plain)
    builder.add_node("inside", inside)
    builder.add_edge(START, "inside")
    builder.add_edge("inside", END)
    watcher = Watcher()
    builder.compile().invoke({"done": False}, {"callbacks": [watcher]})  # type: ignore[arg-type]
    assert watcher.models > 0


def test_work_leaves_an_application_that_is_not_waiting_or_in_progress(
    backend, make_screen
):
    run_id = backend.post(
        "/api/runs",
        json={
            "kind": "dispatch",
            "at_once": 1,
            "set": None,
            "tiny": None,
            "model": "m",
            "effort": "low",
        },
    ).json()["run_id"]
    with db.connection() as conn:
        db.write(
            conn,
            "UPDATE applications SET status = 'decided'"
            " WHERE application_id = 'APP-5001'",
        )
    assert screener.work("APP-5001", run_id) == "APP-5001: decided, left as it is"


def test_a_dispatch_builds_the_checkpoint_saver_once_before_its_branches(
    backend, make_screen, monkeypatch
):
    """Branches reaching an unbuilt cache together would each build a saver."""
    built = []

    class Slow(InMemorySaver):
        def __init__(self) -> None:
            time.sleep(0.05)  # widen the window a racing branch would hit
            built.append(threading.current_thread().name)
            super().__init__()

    checkpoints.shared.cache_clear()
    monkeypatch.setattr(checkpoints, "InMemorySaver", Slow)
    run(3, by_application(scripts(make_screen)))
    assert len(built) == 1
    assert sorted(screens()) == IDS


def test_a_dispatch_skips_an_application_the_service_is_resuming(backend, make_screen):
    resuming = {"APP-5002"}
    dispatcher.run_dispatch(3, by_application(scripts(make_screen)), skip=resuming)
    assert sorted(screens()) == [i for i in IDS if i != "APP-5002"]
    assert application(backend, "APP-5002")["status"] == "waiting"
    assert "start" not in kinds(backend, "APP-5002")
