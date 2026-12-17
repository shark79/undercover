"""The one place the backend talks to the agent's service."""

import httpx
from fastapi import HTTPException

from backend import db, settings
from backend.schemas import StartDispatch, StartEvaluation

TIMEOUT_SECONDS = 5
BUSY = 409
NOT_RUNNING = "The agent's service isn't running"
UNREACHABLE = (
    "The agent could not be reached; the next dispatch picks this up, or for a"
    " screen started alone, its own command (uv run -m agent <id>)."
)


def send(application_id: str) -> None:
    """Ask the agent's service to pick an application back up."""
    url = f"{settings.agent_url()}/api/applications/{application_id}/resume"
    httpx.post(url, timeout=TIMEOUT_SECONDS).raise_for_status()


def resume_after_sign_off(application_id: str) -> None:
    """Tell the agent about a saved sign-off; if it can't be reached, say so.

    The sign-off is committed before this runs, so it stands either way.
    """
    try:
        send(application_id)
    except httpx.HTTPError:
        with db.connection() as conn:
            db.add_step(conn, application_id, "error", UNREACHABLE)


def ask(path: str, body: dict) -> None:
    """Post a start to the agent's service and relay a refusal; write nothing here.

    The service refuses with 409 while it runs something, which is passed on with its
    message; if it can't be reached, say so.
    """
    try:
        answer = httpx.post(
            f"{settings.agent_url()}{path}", json=body, timeout=TIMEOUT_SECONDS
        )
    except httpx.HTTPError as failure:
        raise HTTPException(503, NOT_RUNNING) from failure
    if answer.status_code == BUSY:
        raise HTTPException(BUSY, answer.json()["detail"])
    if answer.is_error:
        raise HTTPException(502, f"The agent's service failed ({answer.status_code})")


def start_dispatch(at_once: int) -> StartDispatch:
    """Ask the agent's service to start a dispatch of up to `at_once` applications."""
    ask("/api/dispatches", {"at_once": at_once})
    return StartDispatch(at_once=at_once)


def start_evaluation(start: StartEvaluation) -> StartEvaluation:
    """Ask the agent's service to start an evaluation of a labelled set."""
    ask("/api/evaluations", start.model_dump())
    return start
