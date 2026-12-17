"""The Langfuse experiment an evaluation is recorded as, on a fake client."""

import json
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest

from agent import api, dispatcher, experiments
from agent.tests.stubs import by_application, screen_script
from backend import db

KEYS = {"LANGFUSE_PUBLIC_KEY": "pk", "LANGFUSE_SECRET_KEY": "sk"}
SCORES = ("decision_correct", "correct", "mistake_cost", "llm_cost", "seconds")


class FakeLangfuse:
    """Records what the experiment would send; a dataset exists once created."""

    def __init__(self, fail=False):
        self.fail = fail
        self.datasets: dict[str, list] = {}
        self.created = []
        self.experiment: dict[str, Any] = {}
        self.flushed = False

    def get_dataset(self, name):
        if name not in self.datasets:
            raise LookupError(name)
        items = [SimpleNamespace(input=i) for i in self.datasets[name]]
        return SimpleNamespace(items=items)

    def create_dataset(self, *, name):
        self.created.append(name)
        self.datasets[name] = []

    def create_dataset_item(self, *, dataset_name, input, id, **rest):
        assert not rest, rest
        self.datasets[dataset_name].append(input)

    def run_experiment(self, **kwargs):
        if self.fail:
            raise RuntimeError("Langfuse is down")
        self.experiment = kwargs

    def flush(self):
        self.flushed = True


@pytest.fixture
def backend(client, monkeypatch):
    monkeypatch.setattr(api, "backend", lambda: nullcontext(client))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.setattr(dispatcher, "INTERVAL", 0.001)
    return client


def record(run, client, monkeypatch):
    """Record the evaluation with the Langfuse keys set, after it was screened."""
    for name, value in KEYS.items():
        monkeypatch.setenv(name, value)
    experiments.record_experiment(run, client)


@pytest.fixture
def evaluated(backend, make_screen):
    """A finished tiny evaluation at N=3 on stub models."""
    scripts = {
        i: screen_script(make_screen("approve", k4="pass"))
        for i in ("APP-5001", "APP-5014", "APP-5018", "APP-5024")
    }
    scripts["APP-5009"] = screen_script(make_screen("reject", k4="fail"))
    return dispatcher.run_evaluation("evaluation", True, 3, by_application(scripts))


def test_an_evaluation_is_recorded_as_one_experiment_on_its_sets_dataset(
    evaluated, monkeypatch
):
    client = FakeLangfuse()
    record(evaluated, client, monkeypatch)
    assert client.created == ["resumescreener-evaluation"]
    assert client.datasets["resumescreener-evaluation"] == [
        {"application_id": i}
        for i in ("APP-5001", "APP-5009", "APP-5014", "APP-5018", "APP-5024")
    ]
    experiment = client.experiment
    assert experiment["name"] == "Swarm N=3"
    assert experiment["run_name"] == evaluated["run_id"]
    assert len(experiment["data"]) == 5
    assert client.flushed


def test_the_task_returns_the_stored_result_and_the_scores_come_from_the_backend(
    evaluated, backend, monkeypatch
):
    client = FakeLangfuse()
    record(evaluated, client, monkeypatch)
    experiment = client.experiment
    first = experiment["data"][0]
    output = experiment["task"](item=first)
    number = evaluated["number"]
    stored = backend.get(f"/api/applications/E{number}-APP-5001").json()
    assert output["decision"] == "approve"
    assert output["score"] == stored["screen"]["score"]
    assert output["session_id"] == evaluated["run_id"]
    assert output["observation"] == f"screen E{number}-APP-5001"
    assert output["cost"] > 0
    (evaluator,) = experiment["evaluators"]
    got = {
        e.name: e.value
        for e in evaluator(input=first.input, output=output, expected_output=None)
    }
    assert set(got) == set(SCORES)
    scores = backend.get(f"/api/evaluations/{evaluated['run_id']}/item_scores").json()
    wanted = next(i for i in scores["items"] if i["application_id"] == "APP-5001")
    assert got == {name: wanted[name] for name in SCORES}


def test_the_run_scores_are_the_measures_with_the_retry_counts(
    evaluated, backend, monkeypatch
):
    client = FakeLangfuse()
    record(evaluated, client, monkeypatch)
    (run_evaluator,) = client.experiment["run_evaluators"]
    got = {e.name: e.value for e in run_evaluator(item_results=[])}
    measures = backend.get(f"/api/evaluations/{evaluated['run_id']}").json()["measures"]
    for name, value in measures.items():
        if value is not None:
            assert got[name] == value, name
    assert got["client_retries"] == evaluated["client_retries"]
    assert {"failed_attempts", "parked", "forced", "checked"} <= set(got)


def test_nothing_of_the_answer_key_reaches_the_dataset_or_the_experiment(
    evaluated, backend, monkeypatch
):
    client = FakeLangfuse()
    record(evaluated, client, monkeypatch)
    experiment = client.experiment
    sent = json.dumps(client.datasets)
    for item in experiment["data"]:
        output = experiment["task"](item=item)
        sent += json.dumps(output)
    with db.reader() as conn:
        keys = [
            json.loads(r["record"])
            for r in db.all_rows(conn, "SELECT record FROM answers")
        ]
    for key in keys:
        assert key["reason"] not in sent
    assert "recruiter" not in sent
    assert "expected_output" not in json.dumps(
        {
            k: v
            for k, v in experiment.items()
            if k not in ("task", "data", "evaluators", "run_evaluators")
        }
    )
    assert all(getattr(i, "expected_output", None) is None for i in experiment["data"])


def test_a_second_evaluation_adds_only_the_items_the_dataset_lacks(
    evaluated, backend, monkeypatch, make_screen
):
    client = FakeLangfuse()
    record(evaluated, client, monkeypatch)
    record(evaluated, client, monkeypatch)
    assert client.created == ["resumescreener-evaluation"]
    assert len(client.datasets["resumescreener-evaluation"]) == 5


def test_a_raising_client_is_logged_and_the_evaluation_stays_finished(
    evaluated, backend, monkeypatch, caplog
):
    client = FakeLangfuse(fail=True)
    record(evaluated, client, monkeypatch)
    assert "experiment" in caplog.text
    assert (
        backend.get(f"/api/runs/{evaluated['run_id']}").json()["status"] == "finished"
    )


def test_with_no_keys_nothing_is_recorded(evaluated):
    client = FakeLangfuse()
    experiments.record_experiment(evaluated, client)
    assert client.created == []
    assert client.experiment == {}
