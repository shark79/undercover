"""The dispatcher: a graph with no model that works a run's applications at once.

In the shape of the course lab: `list` asks the backend for the run's work, `fan_out`
sends each application to `work`, and `max_concurrency` caps how many run together.
It saves no progress of its own: each application saves its own thread, and the
next dispatch finishes what a stopped one left.
"""

import logging
import operator
from collections.abc import Collection
from typing import Annotated, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.errors import NodeError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import RetryPolicy, Send

from agent import api, checkpoints, models, screener, tracing, usage

# The wait before a rate-limited application's first retry, doubling each time.
INTERVAL = 0.5
# Up to a second of jitter keeps 25 rate-limited branches from retrying together.
JITTER = True
ATTEMPTS = 3
log = logging.getLogger(__name__)


class Dispatch(TypedDict):
    """What the dispatcher keeps for one run."""

    run_id: str
    ids: list[str]
    results: Annotated[list[str], operator.add]


class Job(TypedDict):
    """One application to work, in one run."""

    run_id: str
    application_id: str


def fan_out(state: Dispatch) -> list[Send]:
    """Send each application to a screener."""
    run_id = state["run_id"]
    return [Send("work", Job(run_id=run_id, application_id=i)) for i in state["ids"]]


def park(job: Job) -> None:
    """Leave an application in progress for the next dispatch, freeing its slot."""
    try:
        api.park_screening(job["run_id"], job["application_id"])
    except Exception:  # noqa: BLE001
        log.warning("Could not park %s", job["application_id"], exc_info=True)


def retries_ran_out(job: Job, error: NodeError) -> dict[str, list[str]]:
    """The node's error handler: report the application, which `work` has parked."""
    reason = f"{type(error.error).__name__}: {error.error}"
    line = f"{job['application_id']}: still in progress after retries ({reason})"
    return {"results": [line]}


def build(
    llm: BaseChatModel | None = None, skip: Collection[str] = ()
) -> CompiledStateGraph:
    """Build the dispatcher; `llm` is the screeners' model, or the default.

    `skip` is read when the list is made: applications another part of this process
    is resuming after a sign-off, which a dispatch must not carry on as well.
    """

    def list_work(state: Dispatch) -> dict[str, list[str]]:
        """The applications this run works: the backend chooses and orders them."""
        ids = api.get_run_work(state["run_id"])
        return {"ids": [i for i in ids if i not in skip]}

    def worked(job: Job) -> str:
        """Work one application; a failed attempt gets one more try in this dispatch.

        Everything but a rate limit or a timeout is caught here, so no error leaves
        the superstep and cancels the applications still to be sent.
        """
        run_id, application_id = job["run_id"], job["application_id"]
        try:
            before = api.get_application(application_id)["attempts"]
            report = screener.work(application_id, run_id, llm)
            after = api.get_application(application_id)
            if after["status"] == "waiting" and after["attempts"] > before:
                report = screener.work(application_id, run_id, llm)
        except screener.RETRYABLE:
            raise
        except Exception as failure:  # noqa: BLE001
            return f"{application_id}: could not be worked: {failure}"
        return report

    def work_node(state: Job, runtime: Runtime) -> dict[str, list[str]]:
        """Run `worked`, parking the application on its last try.

        The screener's graph runs as a graph of its own, with its own thread, saved at
        the root namespace (checked on LangGraph 1.2.24). It inherits this graph's
        callbacks on purpose, so a traced swarm shows each screen nested in it.
        The error handler runs only after the other branches (checked on LangGraph
        1.2.24), too late at N=1 to free the slot they wait for, so the last try parks.
        """
        try:
            report = worked(state)
        except screener.RETRYABLE:
            info = runtime.execution_info
            if info and info.node_attempt >= ATTEMPTS:
                park(state)
            raise
        return {"results": [report]}

    retry = RetryPolicy(
        initial_interval=INTERVAL,
        jitter=JITTER,
        max_attempts=ATTEMPTS,
        retry_on=screener.RETRYABLE,
    )
    builder = StateGraph(Dispatch)
    builder.add_node("list", list_work)
    builder.add_node(  # pyright: ignore[reportCallIssue]  LangGraph's overloads
        "work",
        work_node,
        input_schema=Job,
        retry_policy=retry,
        error_handler=retries_ran_out,  # pyright: ignore[reportArgumentType]
    )
    builder.add_edge(START, "list")
    builder.add_conditional_edges("list", fan_out, ["work"])
    builder.add_edge("work", END)
    return builder.compile()


def dispatch(
    run_id: str,
    at_once: int,
    llm: BaseChatModel | None = None,
    skip: Collection[str] = (),
    trace: RunnableConfig | None = None,
) -> list[str]:
    """Work the run's applications, up to `at_once` together; return each one's line.

    The checkpoint pool is built here, before the fan-out: `checkpoints.shared` is a
    cache with no lock, so branches reaching it first together could each build one.
    """
    checkpoints.shared()
    graph = build(llm, skip)
    config = RunnableConfig(trace or {})
    config["max_concurrency"] = at_once
    state = graph.invoke({"run_id": run_id}, config)  # type: ignore[arg-type]
    return state["results"]


def finished_run(
    run: dict, at_once: int, llm: BaseChatModel | None, skip: Collection[str]
) -> dict:
    """Work a started run and finish it whatever happens, with the client's retries."""
    usage.install()
    usage.reset()
    try:
        dispatch(run["run_id"], at_once, llm, skip, tracing.traced_run(run, at_once))
    finally:
        finished = api.finish_run(run["run_id"], usage.count())
    return finished


def run_dispatch(
    at_once: int, llm: BaseChatModel | None = None, skip: Collection[str] = ()
) -> dict:
    """Start a dispatch, work it and finish it; return the finished run.

    A run a kill left running is stopped first, since only one runs at a time.
    """
    api.stop_running_runs()
    run = api.start_run("dispatch", at_once, models.model_name(), models.effort())
    return finished_run(run, at_once, llm, skip)


def forget_waiting_threads(run_id: str) -> None:
    """Delete the saved thread of each copy waiting for a sign-off nobody can give.

    A copy's rejection counts as finished, so its progress is cleared. Nothing here
    raises: a thread that can't be cleared is logged, and stays as harmless storage.
    """
    try:
        members = api.get_run(run_id)["applications"]
    except Exception:  # noqa: BLE001
        log.warning("Could not list the copies of run %s", run_id, exc_info=True)
        return
    for member in members:
        if member["status"] != "waiting_for_sign_off":
            continue
        try:
            thread_id = api.get_application(member["application_id"])["thread_id"]
            checkpoints.checkpointer().delete_thread(thread_id)
        except Exception:  # noqa: BLE001
            log.warning("Could not clear %s", member["application_id"], exc_info=True)


def run_evaluation(
    set_name: str, tiny: bool, at_once: int, llm: BaseChatModel | None = None
) -> dict:
    """Start an evaluation, work its copies, finish it and clear the waiting threads.

    The copies are the backend's, made when the run starts; the work list is just
    this run's own, so no queue application is touched. The threads are cleared
    even if the dispatch failed.
    """
    api.stop_running_runs()
    run = api.start_run(
        "evaluation", at_once, models.model_name(), models.effort(), (set_name, tiny)
    )
    try:
        return finished_run(run, at_once, llm, ())
    finally:
        forget_waiting_threads(run["run_id"])
