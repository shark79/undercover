"""The one place the backend talks to the agent's service."""

import httpx

from backend import db, settings

TIMEOUT_SECONDS = 5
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
