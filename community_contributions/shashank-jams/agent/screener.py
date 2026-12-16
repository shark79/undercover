"""The screener harness: screens one application with an agent, reports in a line."""

import json
import re
from uuid import uuid4

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from agent import api, models, tools
from agent.feedback import RepeatedFailure, feedback
from agent.forced import forced_screen
from agent.tracing import traced

RESULT_LIMIT = 500
STEP_LIMIT = 60
NO_SCREEN = "The agent finished without submitting a screen."
NOT_IN_PROGRESS = 409


def label(tool_name: str, route: str | None) -> str:
    """Name a tool call, saying whether a submitted screen was forced or checked."""
    return (
        f"{tool_name} ({route})"
        if tool_name == "submit_screen" and route
        else tool_name
    )


def steps(message: BaseMessage) -> list[dict[str, str]]:
    """Turn one message from the agent into the steps the dashboard shows."""
    if isinstance(message, ToolMessage):
        return [{"kind": "tool_result", "detail": message.text[:RESULT_LIMIT]}]
    if isinstance(message, AIMessage) and message.tool_calls:
        route = message.additional_kwargs.get("submit_screen")
        return [
            {
                "kind": "tool_call",
                "detail": f"{label(c['name'], route)} {json.dumps(c['args'])}",
            }
            for c in message.tool_calls
        ]
    return [{"kind": "reply", "detail": message.text}]


def stream_screen(
    application_id: str, thread_id: str, llm: BaseChatModel | None
) -> None:
    """Run the screener agent on one application, recording each step."""
    agent = create_agent(
        llm or models.model(),
        tools=tools.SCREENER_TOOLS,
        system_prompt=api.get_instructions()["screen"],
        middleware=[
            forced_screen(),
            feedback(tools.SCREENER_TOOLS, stop_on_repeat=True),
        ],
        context_schema=tools.ScreenerContext,
    )
    config = traced(application_id, thread_id)
    config["recursion_limit"] = STEP_LIMIT
    updates = agent.stream(
        {"messages": [{"role": "user", "content": f"Screen {application_id}."}]},
        config=config,
        context=tools.ScreenerContext(application_id),
        stream_mode="updates",
    )
    messages = (m for update in updates for n in update.values() for m in n["messages"])
    try:
        for message in messages:
            for step in steps(message):
                api.record_step(application_id, step)
    except RepeatedFailure as failure:
        api.record_step(
            application_id, {"kind": "tool_result", "detail": failure.feedback}
        )
        raise


def try_screen(application_id: str, thread_id: str, llm: BaseChatModel | None) -> str:
    """Run the screener; return the error it ends on."""
    try:
        stream_screen(application_id, thread_id, llm)
    except Exception as failure:  # noqa: BLE001
        return f"The run failed: {failure}"
    return NO_SCREEN


def fail_if_in_progress(application_id: str, error: str) -> dict:
    """Fail the attempt if the application is still in progress; return the record.

    One atomic call: the backend refuses (409) to fail an application that is no
    longer in progress, such as one the screener decided.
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
    an application still in progress goes back in the queue, or is left for a
    recruiter after its last attempt, and a backend error is reported, not raised.
    If settling the attempt fails twice, the application stays in progress until its
    run finishes or the backend restarts.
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
    error = try_screen(application_id, thread_id, llm)
    try:
        return report(settle(application_id, error), error)
    except Exception as failure:  # noqa: BLE001
        return f"{application_id}: the outcome could not be recorded: {failure}"
