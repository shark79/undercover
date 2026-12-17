"""The screener harness: screens one application on its graph, reports in a line."""

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from agent import api, graph, tools
from agent.tracing import traced

STEP_LIMIT = 60
NO_SCREEN = "The agent finished without submitting a screen."
NOT_IN_PROGRESS = 409
# The two errors a retry can cure: they pass through to the dispatcher's RetryPolicy.
RETRYABLE = (ModelRateLimitError, ModelTimeoutError)
log = logging.getLogger(__name__)


def config_for(
    application_id: str, thread_id: str, run_id: str | None
) -> RunnableConfig:
    """The run config for one application's thread: its id, the limit, the trace."""
    config = traced(application_id, thread_id, run_id)
    config["recursion_limit"] = STEP_LIMIT
    # Pinned, so a screen nested in a swarm doesn't inherit the swarm's N as the cap
    # on its parallel tool calls: it behaves the same inside a swarm and alone.
    config["max_concurrency"] = len(tools.SCREENER_TOOLS)
    config["configurable"] = {"thread_id": thread_id}
    return config


def first_input(application_id: str) -> dict[str, Any]:
    """What a fresh thread starts from."""
    return {
        "messages": [HumanMessage(f"Screen {application_id}.")],
        "application_id": application_id,
    }


@contextmanager
def span(application_id: str, run_id: str | None) -> Iterator[None]:
    """Record the time one graph invoke takes; a failed post is only logged."""
    started = datetime.now(UTC).isoformat()
    try:
        yield
    finally:
        try:
            finished = datetime.now(UTC).isoformat()
            api.record_work(application_id, run_id, started, finished)
        except Exception:  # noqa: BLE001
            log.warning("Could not record work on %s", application_id, exc_info=True)


def run_graph(
    application_id: str,
    thread_id: str,
    run_id: str | None,
    llm: BaseChatModel | None,
    start: Any,
) -> None:
    """Run one application's thread from `start`, saving every step.

    If the thread pauses for a sign-off that has landed meanwhile, it resumes at
    once, in this process.
    """
    screener = graph.build(llm, api.get_instructions()["screen"])
    config = config_for(application_id, thread_id, run_id)
    context = tools.ScreenerContext(application_id, run_id)
    with span(application_id, run_id):
        screener.invoke(start, config, context=context, durability="sync")
    if screener.get_state(config).interrupts:
        signed = api.get_application(application_id)["sign_off"]
        if signed:
            resume = Command(resume=signed)
            with span(application_id, run_id):
                screener.invoke(resume, config, context=context, durability="sync")


def try_screen(
    application_id: str,
    thread_id: str,
    run_id: str | None,
    llm: BaseChatModel | None,
    start: Any,
) -> str:
    """Run the screener's thread; return the error it ends on."""
    try:
        run_graph(application_id, thread_id, run_id, llm, start)
    except RETRYABLE:
        raise
    except Exception as failure:  # noqa: BLE001
        return f"The run failed: {failure}"
    return NO_SCREEN


def fail_if_in_progress(application_id: str, error: str) -> dict:
    """Fail the attempt if the application is still in progress; return the record.

    One atomic call: the backend refuses (409) to fail one that is no longer in
    progress or is already screened.
    """
    try:
        return api.fail_screening(application_id, error)
    except api.Refused as refusal:
        if refusal.status != NOT_IN_PROGRESS:
            raise
        return api.get_application(application_id)


def settle(application_id: str, error: str) -> dict:
    """Settle the attempt, trying twice: one left in progress blocks its run."""
    try:
        return fail_if_in_progress(application_id, error)
    except Exception:  # noqa: BLE001
        return fail_if_in_progress(application_id, error)


def report(application: dict, error: str) -> str:
    """Describe where an application stands, from the backend's record of it."""
    application_id = application["application_id"]
    stored = application["screen"]
    if stored:
        sentence = re.split(r"(?<=[.!?])\s", stored["rationale"])[0]
        where = tools.standing(application, "not released")
        return (
            f"{application_id}: {stored['decision']}, {stored['score']:.1f}, "
            f"{where}. {sentence}"
        )
    limit = application["max_attempts"]
    if application["status"] == "left_for_recruiter":
        return (
            f"{application_id}: left for a recruiter after {limit} failed "
            f"attempts: {error}"
        )
    attempt = f"attempt {application['attempts']} of {limit}"
    return f"{application_id}: back in the queue ({attempt}): {error}"


def screen_application(
    application_id: str, run_id: str | None, llm: BaseChatModel | None = None
) -> str:
    """Screen one application, in a run or alone, and return a one-line report.

    This is the one place that catches a failure, so nothing reaches the dispatcher:
    an application with no screen goes back in the queue, or is left for a
    recruiter after its last attempt, and a backend error is reported, not raised.
    A stop is not caught: a kill, or Ctrl-C on a screen alone, leaves the
    application in progress, with its thread, attempt and count, for the next
    dispatch to carry on if it was in a run, or `uv run -m agent <id>` if it was
    alone. A rate limit or a timeout is not caught either: it is raised, with the
    application in progress, for the dispatcher's retry.
    """
    thread_id = uuid4().hex
    try:
        if run_id:
            api.start_run_screening(run_id, application_id, thread_id)
        else:
            api.start_screening(application_id, thread_id)
    except api.Refused as refusal:
        return f"{application_id}: could not start: {refusal.detail}"
    except Exception as failure:  # noqa: BLE001
        return f"{application_id}: could not start: {failure}"
    error = try_screen(
        application_id, thread_id, run_id, llm, first_input(application_id)
    )
    try:
        return report(settle(application_id, error), error)
    except Exception as failure:  # noqa: BLE001
        return f"{application_id}: the outcome could not be recorded: {failure}"


def try_carry_on(record: dict, llm: BaseChatModel | None) -> str:
    """Carry an in-progress application on from its saved thread; return the error.

    Only a thread with no screen reaches the model. A screened one is resumed at a
    signed-off pause, or else released directly, never through the graph.
    """
    application_id, thread_id = record["application_id"], record["thread_id"]
    run_id = record["run_id"]
    try:
        config = config_for(application_id, thread_id, run_id)
        saved = graph.build(llm, "").get_state(config)
        if record["screen"]:
            if saved.interrupts and record["sign_off"]:
                resume = Command(resume=record["sign_off"])
                run_graph(application_id, thread_id, run_id, llm, resume)
            else:
                graph.release(application_id)
        elif saved.next:
            run_graph(application_id, thread_id, run_id, llm, None)
        elif not saved.values:
            run_graph(
                application_id, thread_id, run_id, llm, first_input(application_id)
            )
    except RETRYABLE:
        raise
    except Exception as failure:  # noqa: BLE001
        return f"The run failed: {failure}"
    return NO_SCREEN


def settled_carry_on(record: dict, llm: BaseChatModel | None) -> str:
    """Carry an in-progress application on and report where it stands.

    One guard, as in screen_application: an error, or an end with no screen,
    settles the attempt, so nothing is left in progress with no one on it. A rate
    limit or a timeout is not settled: it reaches the caller, the application still
    in progress on its saved thread.
    """
    application_id = record["application_id"]
    error = try_carry_on(record, llm)
    try:
        return report(settle(application_id, error), error)
    except Exception as failure:  # noqa: BLE001
        return f"{application_id}: the outcome could not be recorded: {failure}"


def carry_on(application_id: str, llm: BaseChatModel | None = None) -> str:
    """Carry on an application left in progress, and return a one-line report.

    A rate limit or a timeout leaves it in progress: it says so, and the same
    command carries it on, or the next dispatch if it was in a run.
    """
    try:
        record = api.get_application(application_id)
    except Exception as failure:  # noqa: BLE001
        return f"{application_id}: could not be carried on: {failure}"
    if record["status"] != "in_progress":
        return f"{application_id}: {record['status']}, left as it is"
    try:
        return settled_carry_on(record, llm)
    except RETRYABLE as failure:
        return still_in_progress(application_id, failure)


def still_in_progress(application_id: str, failure: Exception) -> str:
    """Say an application hit a rate limit or a timeout and is still in progress."""
    return (
        f"{application_id}: still in progress ({type(failure).__name__}): "
        "run the same command again"
    )


def work(application_id: str, run_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one application in a run, and return a one-line report.

    The dispatcher's only door to the screener: a waiting application is started,
    one left in progress in a run is moved into this run and carried on, so its cost,
    time and trace record under this run. A rate limit or a timeout is raised, not
    settled, for the dispatcher's retry; any other failure settles the attempt.
    """
    try:
        record = api.get_application(application_id)
        if record["status"] == "in_progress":
            record = api.carry_on_in_run(run_id, application_id)
    except Exception as failure:  # noqa: BLE001
        return f"{application_id}: could not be worked: {failure}"
    if record["status"] == "waiting":
        return screen_application(application_id, run_id, llm)
    if record["status"] != "in_progress":
        return f"{application_id}: {record['status']}, left as it is"
    return settled_carry_on(record, llm)


def resume_if_paused(application_id: str) -> str:
    """Resume a thread paused at its sign-off, once the sign-off is saved.

    Anything else is left alone: a thread still running reaches the sign-off
    itself, and the screener resumes it there.
    """
    try:
        record = api.get_application(application_id)
        thread_id = record["thread_id"]
        config = config_for(application_id, thread_id, record["run_id"])
        paused = thread_id and graph.build(None, "").get_state(config).interrupts
        if not (record["sign_off"] and record["status"] == "in_progress" and paused):
            return f"{application_id}: not paused at a saved sign-off, left as it is"
    except Exception as failure:  # noqa: BLE001
        return f"{application_id}: could not be resumed: {failure}"
    return carry_on(application_id)


def screen_alone(application_id: str, llm: BaseChatModel | None = None) -> str:
    """Screen one application alone, or carry it on if it was left in progress."""
    try:
        in_progress = api.get_application(application_id)["status"] == "in_progress"
    except Exception:  # noqa: BLE001  screen_application reports why it can't start
        in_progress = False
    if in_progress:
        return carry_on(application_id, llm)
    try:
        return screen_application(application_id, None, llm)
    except RETRYABLE as failure:
        return still_in_progress(application_id, failure)
