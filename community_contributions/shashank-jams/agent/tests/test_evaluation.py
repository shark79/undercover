"""An evaluation: the dispatcher on copies of a labelled set, the queue untouched."""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from langchain_core.runnables import RunnableConfig

from agent import api, checkpoints, dispatcher, screener
from agent.tests.stubs import by_application, screen_script
from backend import db

# The tiny evaluation set: APP-5009's answers fail K4, the others pass it.
TINY = ["APP-5001", "APP-5009", "APP-5014", "APP-5018", "APP-5024"]


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.setattr(dispatcher, "INTERVAL", 0.001)
    monkeypatch.setattr(dispatcher, "JITTER", False)
    return client


def scripts(make_screen):
    """Approve, reject on K4, reject needing a sign-off, approve, hold."""
    return {
        "APP-5001": screen_script(make_screen("approve")),
        "APP-5009": screen_script(make_screen("reject", k4="fail")),
        "APP-5014": screen_script(make_screen("reject")),
        "APP-5018": screen_script(make_screen("approve")),
        "APP-5024": screen_script(make_screen("hold")),
    }


def rows(sql):
    with db.reader() as conn:
        return db.all_rows(conn, sql)


def test_an_evaluation_screens_copies_and_leaves_the_queue_as_it_was(
    backend, make_screen
):
    queue = backend.get("/api/applications").json()
    finished = dispatcher.run_evaluation(
        "evaluation", True, 3, by_application(scripts(make_screen))
    )
    assert backend.get("/api/applications").json() == queue
    assert (finished["kind"], finished["status"], finished["set"]) == (
        "evaluation",
        "finished",
        "evaluation",
    )
    assert [a["application_id"] for a in finished["applications"]] == [
        f"E{finished['number']}-{i}" for i in TINY
    ]
    assert (
        rows("SELECT application_id FROM screens WHERE application_id LIKE 'APP%'")
        == []
    )
    detail = backend.get(f"/api/evaluations/{finished['run_id']}").json()
    decided = {r["original_id"]: r["agent_decision"] for r in detail["rows"]}
    assert decided == {
        "APP-5001": "approve",
        "APP-5009": "reject",
        "APP-5014": "reject",
        "APP-5018": "approve",
        "APP-5024": "hold",
    }
    assert detail["measures"]["straight_through"] == pytest.approx(4 / 5)


def test_a_rejection_waiting_for_a_sign_off_counts_and_its_thread_is_gone(
    backend, make_screen
):
    finished = dispatcher.run_evaluation(
        "evaluation", True, 2, by_application(scripts(make_screen))
    )
    waiting, approved = (
        backend.get(f"/api/applications/E{finished['number']}-{i}").json()
        for i in ("APP-5014", "APP-5001")
    )
    assert waiting["status"] == "waiting_for_sign_off"
    assert waiting["screen"]["decision"] == "reject"
    row = {
        r["original_id"]: r
        for r in backend.get(f"/api/evaluations/{finished['run_id']}").json()["rows"]
    }["APP-5014"]
    assert row["agent_decision"] == "reject"
    config = RunnableConfig(configurable={"thread_id": waiting["thread_id"]})
    assert checkpoints.checkpointer().get_tuple(config) is None
    kept = RunnableConfig(configurable={"thread_id": approved["thread_id"]})
    assert checkpoints.checkpointer().get_tuple(kept) is not None


def test_one_thread_that_cannot_be_cleared_leaves_the_others_cleared(
    backend, make_screen, monkeypatch
):
    scripted = scripts(make_screen)
    scripted["APP-5018"] = screen_script(make_screen("reject"))
    cleared = []

    class Saver:
        def delete_thread(self, thread_id):
            if not cleared:
                cleared.append(None)
                raise RuntimeError("the database dropped")
            cleared.append(thread_id)

    monkeypatch.setattr(
        dispatcher,
        "checkpoints",
        SimpleNamespace(shared=checkpoints.shared, checkpointer=Saver),
    )
    finished = dispatcher.run_evaluation(
        "evaluation", True, 3, by_application(scripted)
    )
    assert finished["status"] == "finished"
    assert len(cleared) == 2
    assert cleared[0] is None
    assert cleared[1]


def test_the_threads_are_cleared_even_when_the_dispatch_fails_after_screening(
    backend, make_screen, monkeypatch
):
    real = dispatcher.dispatch

    def screen_then_break(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError("the dispatch broke after its screens")

    monkeypatch.setattr(dispatcher, "dispatch", screen_then_break)
    with pytest.raises(RuntimeError, match="broke after"):
        dispatcher.run_evaluation(
            "evaluation", True, 3, by_application(scripts(make_screen))
        )
    (run,) = rows("SELECT run_id, status, number FROM runs")
    assert run["status"] == "finished"
    waiting = backend.get(f"/api/applications/E{run['number']}-APP-5014").json()
    assert waiting["status"] == "waiting_for_sign_off"
    config = RunnableConfig(configurable={"thread_id": waiting["thread_id"]})
    assert checkpoints.checkpointer().get_tuple(config) is None


def test_a_dispatch_leaves_a_stopped_evaluations_copies_alone(backend, make_screen):
    with db.connection() as conn:
        db.write(
            conn,
            "UPDATE applications SET status = 'decided'"
            " WHERE application_id <> 'APP-5001'",
        )
    run = api.start_run("evaluation", 2, "m", "low", ("evaluation", True))
    copy_id = run["applications"][0]["application_id"]
    api.start_run_screening(run["run_id"], copy_id, "copy-thread")
    api.stop_running_runs()
    scripted = {"APP-5001": screen_script(make_screen("approve"))}
    finished = dispatcher.run_dispatch(2, by_application(scripted))
    assert [a["application_id"] for a in finished["applications"]] == ["APP-5001"]
    copy = backend.get(f"/api/applications/{copy_id}").json()
    assert (copy["status"], copy["thread_id"]) == ("in_progress", "copy-thread")
    assert copy["run_id"] == run["run_id"]
    stopped = backend.get(f"/api/runs/{run['run_id']}").json()
    assert stopped["status"] == "stopped"
    steps = backend.get(f"/api/applications/{copy_id}/steps").json()
    assert [s["kind"] for s in steps] == ["start"]


def test_a_failed_read_while_clearing_the_threads_leaves_the_finished_run_as_it_is(
    backend, make_screen, monkeypatch
):
    class Down:
        """The dispatcher's view of the api, with the one read failing."""

        def __getattr__(self, name):
            return getattr(api, name)

        def get_run(self, run_id):
            raise api.Refused(503, "the backend dropped")

    monkeypatch.setattr(dispatcher, "api", Down())
    finished = dispatcher.run_evaluation(
        "evaluation", True, 3, by_application(scripts(make_screen))
    )
    assert finished["status"] == "finished"


def test_a_copy_a_stopped_evaluation_left_in_progress_is_not_screened_alone(
    backend, make_screen
):
    run = api.start_run("evaluation", 2, "m", "low", ("evaluation", True))
    copy_id = run["applications"][0]["application_id"]
    api.start_run_screening(run["run_id"], copy_id, "copy-thread")
    api.stop_running_runs()
    path = f"/api/evaluations/{run['run_id']}"
    quality = ("decision_accuracy", "accuracy", "mistake_cost", "straight_through")

    def results():
        measures = backend.get(path).json()["measures"]
        return {name: measures[name] for name in quality}

    before = results()
    model = by_application({"APP-5001": screen_script(make_screen("approve"))})
    screener.screen_alone(copy_id, model)
    assert rows("SELECT * FROM screens") == []
    assert results() == before
