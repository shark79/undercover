"""The screener harness: screens one application on its graph, reports in a line."""

import re
from typing import Any
from uuid import uuid4

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from agent import api, graph, tools
from agent.tracing import traced

STEP_LIMIT = 60
NO_SCREEN = "The agent finished without submitting a screen."
NOT_IN_PROGRESS = 409


def config_for(application_id: str, thread_id: str) -> RunnableConfig:
    """The run config for one application's thread: its id, the limit, the trace."""
    config = traced(application_id, thread_id)
    config["recursion_limit"] = STEP_LIMIT
    config["configurable"] = {"thread_id": thread_id}
    return config


def first_input(application_id: str) -> dict[str, Any]:
    """What a fresh thread starts from."""
    return {
        "messages": [HumanMessage(f"Screen {application_id}.")],
        "application_id": application_id,
    }


def run_graph(
    application_id: str, thread_id: str, llm: BaseChatModel | None, start: Any
) -> None:
    """Run one application's thread from `start`, saving every step.

    If the thread pauses for a sign-off that has landed meanwhile, it resumes at
    once, in this process.
    """
    screener = graph.build(llm, api.get_instructions()["screen"])
    config = config_for(application_id, thread_id)
    context = tools.ScreenerContext(application_id)
    screener.invoke(start, config, context=context, durability="sync")
    if screener.get_state(config).interrupts:
        signed = api.get_application(application_id)["sign_off"]
        if signed:
            resume = Command(resume=signed)
            screener.invoke(resume, config, context=context, durability="sync")


def try_screen(
    application_id: str, thread_id: str, llm: BaseChatModel | None, start: Any
) -> str:
    """Run the screener's thread; return the error it ends on."""
    try:
        run_graph(application_id, thread_id, llm, start)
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

    This is the one place that catches a failure, so nothing reaches the queue agent:
    an application with no screen goes back in the queue, or is left for a
    recruiter after its last attempt, and a backend error is reported, not raised.
    A stop (Ctrl-C, a kill) is not caught here: alone, the application stays in
    progress with its thread; in a run, run_queue still finishes the run and
    fails it (until durable phase 5).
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
    error = try_screen(application_id, thread_id, llm, first_input(application_id))
    try:
        return report(settle(application_id, error), error)
    except Exception as failure:  # noqa: BLE001
        return f"{application_id}: the outcome could not be recorded: {failure}"
