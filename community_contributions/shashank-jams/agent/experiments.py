"""Record a finished evaluation as a Langfuse experiment, as labs/week2day1.ipynb does.

The dataset holds one item per application, with no expected output: the recruiters'
decisions stay in the backend, which scores. The experiment's task makes no model
call. It returns the copy's stored result, so the experiment mirrors the evaluation
instead of running it a second time.
"""

import logging
import os
from typing import Any

from langfuse import Evaluation, get_client

from agent import api, tracing
from agent.tracing import KEYS

DATASETS = {
    "evaluation": "resumescreener-evaluation",
    "held_out": "resumescreener-held-out",
}
ITEM_SCORES = ("decision_correct", "correct", "mistake_cost", "llm_cost", "seconds")
log = logging.getLogger(__name__)


def dataset_items(client: Any, name: str, originals: list[str]) -> list[Any]:
    """Return the dataset's items for these applications, adding any it lacks."""
    try:
        dataset = client.get_dataset(name)
    except Exception:  # noqa: BLE001  a dataset that isn't there yet
        client.create_dataset(name=name)
        dataset = client.get_dataset(name)
    present = {i.input["application_id"] for i in dataset.items}
    missing = [o for o in originals if o not in present]
    for original in missing:
        client.create_dataset_item(
            dataset_name=name, input={"application_id": original}, id=original
        )
    if missing:
        dataset = client.get_dataset(name)
    return [i for i in dataset.items if i.input["application_id"] in originals]


def stored_result(copy_id: str, run_id: str, scores: dict[str, Any]) -> dict[str, Any]:
    """The copy's own result: its decision and score, where its screen is, cost, time.

    The screen ran nested in the evaluation's trace, whose session is the run's id,
    as the observation `screen <copy id>`.
    """
    application = api.get_application(copy_id)
    screen = application["screen"]
    return {
        "decision": screen["decision"] if screen else None,
        "score": screen["score"] if screen else None,
        "session_id": run_id,
        "observation": tracing.screen_name(copy_id),
        "cost": scores["llm_cost"],
        "seconds": scores["seconds"],
    }


def upload(run: dict[str, Any], client: Any) -> None:
    """Send the experiment: a task returning stored results, scored by the backend."""
    scored = api.get_item_scores(run["run_id"])
    items = {i["application_id"]: i for i in scored["items"]}
    run_id = run["run_id"]
    results = {o: stored_result(i["copy_id"], run_id, i) for o, i in items.items()}

    def task(*, item: Any, **_: Any) -> dict[str, Any]:
        return results[item.input["application_id"]]

    def item_scores(*, input: dict[str, str], **_: Any) -> list[Evaluation]:  # noqa: A002
        item = items[input["application_id"]]
        return [Evaluation(name=n, value=item[n]) for n in ITEM_SCORES]

    def run_scores(**_: Any) -> list[Evaluation]:
        return [Evaluation(name=n, value=v) for n, v in scored["measures"].items()]

    client.run_experiment(
        name=f"Swarm N={run['at_once']}",
        run_name=run["run_id"],
        data=dataset_items(client, DATASETS[run["set"]], list(items)),
        task=task,
        evaluators=[item_scores],
        run_evaluators=[run_scores],
        metadata={
            "run_id": run["run_id"],
            "at_once": str(run["at_once"]),
            "set": run["set"],
            "model": run["model"],
            "effort": run["effort"],
        },
    )
    client.flush()


def record_experiment(run: dict[str, Any], client: Any | None = None) -> None:
    """Record a finished evaluation, when the Langfuse keys are set.

    A failed upload is logged and never fails the evaluation, which is already done.
    """
    if not all(os.getenv(k) for k in KEYS):
        return
    try:
        upload(run, client or get_client())
    except Exception:
        log.warning("Could not record the Langfuse experiment", exc_info=True)
