"""The screener: an agent that screens one application and reports in one line."""

import json
import re
from typing import Any
from uuid import uuid4

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool, tool

from agent import api, models
from agent.feedback import RepeatedFailure, feedback
from agent.forced import forced_screen
from backend.schemas import Ratings, Screen

RESULT_LIMIT = 500
STEP_LIMIT = 60
NO_SCREEN = "The agent finished without submitting a screen."
STANDING = {
    "waiting_for_sign_off": "waiting for sign-off",
    "decided": "ready to release",
}


def accepted(body: dict[str, Any]) -> str:
    """Say in one short line that the backend accepted a screen."""
    stored = body["screen"]
    standing = STANDING[body["status"]]
    if stored["decision"] == "hold":
        standing = "a hold for a recruiter"
    return f"Accepted: {stored['decision']}, score {stored['score']:.1f}, {standing}"


def read_texts(base: str, ids: list[str]) -> str:
    """Return the texts of the sections, recording a read step for each.

    If any id is unknown, return the refusals alone and read nothing.
    """
    replies = [api.call("GET", f"/api/sections/{i}") for i in ids]
    refused = [r for r in replies if r.startswith("Refused (")]
    if refused:
        return "\n".join(refused)
    sections = [json.loads(r) for r in replies]
    for section in sections:
        detail = f"{section['section_id']}: {section['title']}"
        api.call("POST", f"{base}/steps", {"kind": "read", "detail": detail})
    return "\n\n".join(s["text"] for s in sections)


def tools_for(application_id: str) -> list[BaseTool]:
    """Return the screener's tools, each bound to the one application it screens."""
    base = f"/api/applications/{application_id}"

    @tool
    def get_screening_input() -> str:
        """Read the application: resume, screening answers, questions, cover letter."""
        return api.call("GET", f"{base}/screening-input")

    @tool
    def get_candidate_history() -> str:
        """Read the candidate's earlier applications to Company XYZ."""
        return api.call("GET", f"{base}/history")

    @tool
    def read_sections(ids: list[str]) -> str:
        """Read sections of the rubric and the job description, all in one call."""
        return read_texts(base, ids)

    @tool
    def calculate_score(ratings: Ratings) -> str:
        """Work out the score from the eight ratings, each with its evidence."""
        return api.call("POST", "/api/score", ratings.model_dump())

    @tool(args_schema=Screen)
    def submit_screen(**screen: Any) -> str:
        """Submit the screen. The backend adds the score and any sign-off needed."""
        reply = api.call("POST", f"{base}/screen", Screen(**screen).model_dump())
        if reply.startswith("Refused ("):
            return reply
        stored = json.loads(reply)["screen"]
        standing = STANDING[json.loads(reply)["status"]]
        if stored["decision"] == "hold":
            standing = "a hold for a recruiter"
        return (
            f"Accepted: {stored['decision']}, score {stored['score']:.1f}, {standing}"
        )

    @tool
    def release_decision() -> str:
        """Release an approve or reject to the candidate, once it is final."""
        reply = api.call("POST", f"{base}/release")
        return reply if reply.startswith("Refused (") else "Released"

    return [
        get_screening_input,
        get_candidate_history,
        read_sections,
        calculate_score,
        submit_screen,
        release_decision,
    ]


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


def record(application_id: str, step: dict[str, str]) -> None:
    """Record one step on the application."""
    api.call("POST", f"/api/applications/{application_id}/steps", step)


def work(application_id: str, instructions: str, llm: BaseChatModel | None) -> None:
    """Run the screener on one application, recording each step."""
    agent = create_agent(
        llm or models.model(),
        tools=tools_for(application_id),
        system_prompt=instructions,
        middleware=[forced_screen(), feedback()],
    )
    updates = agent.stream(
        {"messages": [{"role": "user", "content": f"Screen {application_id}."}]},
        config={"recursion_limit": STEP_LIMIT},
        stream_mode="updates",
    )
    messages = (m for update in updates for n in update.values() for m in n["messages"])
    for message in messages:
        for step in steps(message):
            record(application_id, step)


def fail_if_unfinished(application_id: str, error: str) -> None:
    """Send an application that is still in progress back, counting a failed attempt."""
    base = f"/api/applications/{application_id}"
    with api.backend() as client:
        status = client.get(base).json()["status"]
    if status == "in_progress":
        api.call("POST", f"{base}/fail", {"error": error})


def report(application_id: str) -> str:
    """Describe where an application stands, from the backend's record of it."""
    base = f"/api/applications/{application_id}"
    with api.backend() as client:
        body = client.get(base).json()
        recorded = client.get(f"{base}/steps").json()
    stored = body["screen"]
    if stored:
        if body["status"] == "waiting_for_sign_off":
            standing = "waiting for sign-off"
        elif stored["decision"] == "hold":
            standing = "a hold for a recruiter"
        else:
            standing = "released" if body["released_at"] else "not released"
        sentence = re.split(r"(?<=[.!?])\s", stored["rationale"])[0]
        return (
            f"{application_id}: {stored['decision']}, {stored['score']:.1f}, "
            f"{standing}. {sentence}"
        )
    error = next(s["detail"] for s in reversed(recorded) if s["kind"] == "error")
    if body["status"] == "left_for_recruiter":
        return (
            f"{application_id}: left for a recruiter after two failed attempts: {error}"
        )
    attempt = f"attempt {body['attempts']} of 2"
    return f"{application_id}: back in the queue ({attempt}): {error}"


def screen_application(application_id: str, llm: BaseChatModel | None = None) -> str:
    """Screen one application and return a one-line report of where it stands.

    This is the one place that catches a failure: whatever goes wrong, an application
    still in progress goes back in the queue, or is left for a recruiter at two.
    """
    base = f"/api/applications/{application_id}"
    with api.backend() as client:
        started = client.post(f"{base}/start", json={"thread_id": uuid4().hex})
        if not started.is_success:
            return f"{application_id}: could not start: {started.json()['detail']}"
        instructions = client.get("/api/instructions").json()["screen"]
    try:
        work(application_id, instructions, llm)
        error = NO_SCREEN
    except RepeatedFailure as failure:
        record(application_id, {"kind": "tool_result", "detail": failure.feedback})
        error = f"The run failed: {failure}"
    except Exception as failure:  # noqa: BLE001
        error = f"The run failed: {failure}"
    fail_if_unfinished(application_id, error)
    return report(application_id)
