"""The one client for the ResumeScreener backend, shared by both agents."""

from typing import Any

import httpx

BACKEND_URL = "http://localhost:8100"
# A request may queue behind the backend's pool and its write lock: wait, not fail.
TIMEOUT_SECONDS = 300
REFUSAL = "Refused"


class Refused(Exception):
    """The backend turned a request down."""

    def __init__(self, status: int, detail: Any) -> None:
        super().__init__(f"{REFUSAL} ({status}): {detail}")
        self.status = status
        self.detail = detail


def backend() -> httpx.Client:
    """Return a client for the ResumeScreener backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=TIMEOUT_SECONDS)


def call(method: str, path: str, body: Any = None) -> Any:
    """Call the backend and return its parsed reply, or raise Refused."""
    with backend() as client:
        response = client.request(method, path, json=body)
    if response.is_success:
        return response.json()
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        detail = response.text
    raise Refused(response.status_code, detail)


def list_applications() -> list[dict[str, Any]]:
    """Return the queue, in order."""
    return call("GET", "/api/applications")


def waiting_applications() -> list[dict[str, Any]]:
    """Return the waiting applications, oldest first."""
    return [a for a in list_applications() if a["status"] == "waiting"]


def get_application(application_id: str) -> dict[str, Any]:
    """Return one application."""
    return call("GET", f"/api/applications/{application_id}")


def get_screening_input(application_id: str) -> dict[str, Any]:
    """Return what the screener reads of an application."""
    return call("GET", f"/api/applications/{application_id}/screening-input")


def get_candidate_history(application_id: str) -> list[dict[str, Any]]:
    """Return the candidate's earlier applications."""
    return call("GET", f"/api/applications/{application_id}/history")


def list_steps(application_id: str) -> list[dict[str, Any]]:
    """Return the steps recorded on an application."""
    return call("GET", f"/api/applications/{application_id}/steps")


def record_step(application_id: str, step: dict[str, str]) -> dict[str, Any]:
    """Record one step on an application."""
    return call("POST", f"/api/applications/{application_id}/steps", step)


def start_screening(application_id: str, thread_id: str) -> dict[str, Any]:
    """Start screening an application outside any run."""
    body = {"thread_id": thread_id}
    return call("POST", f"/api/applications/{application_id}/start", body)


def start_run_screening(
    run_id: str, application_id: str, thread_id: str
) -> dict[str, Any]:
    """Start screening an application in a run."""
    path = f"/api/runs/{run_id}/applications/{application_id}/start"
    return call("POST", path, {"thread_id": thread_id})


def fail_screening(application_id: str, error: str) -> dict[str, Any]:
    """Record a failed screen of an application."""
    body = {"error": error}
    return call("POST", f"/api/applications/{application_id}/fail", body)


def submit_screen(application_id: str, screen: dict[str, Any]) -> dict[str, Any]:
    """Submit a screen for an application."""
    return call("POST", f"/api/applications/{application_id}/screen", screen)


def release_decision(application_id: str) -> dict[str, Any]:
    """Release an application's decision to the candidate."""
    return call("POST", f"/api/applications/{application_id}/release")


def calculate_score(ratings: dict[str, Any]) -> dict[str, Any]:
    """Work out the score from eight ratings."""
    return call("POST", "/api/score", ratings)


def calculate_months(
    application_id: str, roles: list[dict[str, Any]]
) -> dict[str, Any]:
    """Count an application's K1 and K2 months from its labelled roles."""
    return call("POST", f"/api/applications/{application_id}/months", {"roles": roles})


def read_section(section_id: str) -> dict[str, Any]:
    """Return one section of the rubric or the job description."""
    return call("GET", f"/api/sections/{section_id}")


def get_instructions() -> dict[str, str]:
    """Return the instructions of both agents."""
    return call("GET", "/api/instructions")


def record_model_call(
    application_id: str, run_id: str | None, metered: dict[str, Any]
) -> dict[str, Any]:
    """Record one model call: its input and output tokens, cost and seconds."""
    body = {"application_id": application_id, "run_id": run_id, **metered}
    return call("POST", "/api/model-calls", body)


def record_work(
    application_id: str, run_id: str | None, started_at: str, finished_at: str
) -> dict[str, Any]:
    """Record one span of work on an application."""
    body = {
        "application_id": application_id,
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
    }
    return call("POST", "/api/work", body)


def start_run(
    kind: str,
    at_once: int,
    model: str,
    effort: str,
    labelled: tuple[str | None, bool | None] = (None, None),
) -> dict[str, Any]:
    """Start a run of up to `at_once` screeners: a dispatch, or an evaluation.

    `labelled` is an evaluation's set and whether it is tiny; a dispatch has neither.
    """
    set_name, tiny = labelled
    body = {
        "kind": kind,
        "at_once": at_once,
        "set": set_name,
        "tiny": tiny,
        "model": model,
        "effort": effort,
    }
    return call("POST", "/api/runs", body)


def stop_running_runs() -> dict[str, Any]:
    """Mark every run still running as stopped."""
    return call("POST", "/api/runs/stop-running")


def get_item_scores(run_id: str) -> dict[str, Any]:
    """Return an evaluation's score numbers: no recruiter decision among them."""
    return call("GET", f"/api/evaluations/{run_id}/item_scores")


def get_run(run_id: str) -> dict[str, Any]:
    """Return one run."""
    return call("GET", f"/api/runs/{run_id}")


def get_run_work(run_id: str) -> list[str]:
    """Return the ids a dispatch works: in progress in a dispatch, then waiting."""
    return call("GET", f"/api/runs/{run_id}/work")


def carry_on_in_run(run_id: str, application_id: str) -> dict[str, Any]:
    """Move an application left in progress in a run into this run."""
    return call("POST", f"/api/runs/{run_id}/applications/{application_id}/carry-on")


def park_screening(run_id: str, application_id: str) -> dict[str, Any]:
    """Leave an application in progress for the next dispatch, freeing its slot."""
    return call("POST", f"/api/runs/{run_id}/applications/{application_id}/park")


def finish_run(run_id: str, client_retries: int) -> dict[str, Any]:
    """Finish a run; the backend writes its summary from its records."""
    return call(
        "POST", f"/api/runs/{run_id}/finish", {"client_retries": client_retries}
    )
