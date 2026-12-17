"""The agent's service, its entry point beside the CLI: uv run -m agent.service.

The backend calls it to start a dispatch or an evaluation, and once a sign-off is
saved, to pick that application back up. It listens on the address in
RESUMESCREENER_AGENT, the one the backend calls.
"""

import logging
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from urllib.parse import urlparse

import uvicorn
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel

from agent import checkpoints, dispatcher, experiments, screener
from backend import settings
from backend.schemas import StartDispatch, StartEvaluation

BUSY = "A dispatch or an evaluation is already running"
log = logging.getLogger("uvicorn.error")
# Held for as long as a dispatch or an evaluation runs: a second start gets a 409.
running = threading.Lock()
# The applications being resumed after a sign-off, which a dispatch leaves alone.
resuming: set[str] = set()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Built once before any request: two resumes at once can't build two pools.
    checkpoints.shared()
    yield


app = FastAPI(title="ResumeScreener Agent", lifespan=lifespan)


def resume_and_log(application_id: str) -> None:
    """Resume a signed-off application and log the line it ends on."""
    resuming.add(application_id)
    try:
        log.info(screener.resume_if_paused(application_id))
    finally:
        resuming.discard(application_id)


def dispatch_and_log(body: StartDispatch) -> None:
    """Run a dispatch, log how it ended, and free the busy flag whatever happens.

    `run_dispatch` stops any run a kill left running before it starts its own.
    """
    try:
        run = dispatcher.run_dispatch(body.at_once, skip=resuming)
        log.info("Dispatch %s: %s", run.get("number"), run.get("summary"))
    except Exception:
        log.exception("The dispatch failed")
    finally:
        running.release()


def evaluate_and_log(body: StartEvaluation) -> None:
    """Run an evaluation, record its experiment, and free the busy flag whatever.

    `run_evaluation` stops any run a kill left running, finishes its own run and
    clears the copies' waiting threads. The experiment is recorded last, and a
    failed upload is logged by `experiments.record_experiment`, never raised.
    """
    try:
        run = dispatcher.run_evaluation(body.set, body.tiny, body.at_once)
        log.info("Evaluation %s: %s", run.get("number"), run.get("summary"))
        experiments.record_experiment(run)
    except Exception:
        log.exception("The evaluation failed")
    finally:
        running.release()


def start_in_background(target: Callable[..., None], body: BaseModel) -> None:
    """Take the busy flag and run `target(body)` on a thread, which releases it.

    The one lock covers dispatches and evaluations: a second start gets a 409.
    """
    if not running.acquire(blocking=False):
        raise HTTPException(409, BUSY)
    thread = threading.Thread(target=target, args=(body,), daemon=True)
    try:
        thread.start()
    except BaseException:
        running.release()
        raise


@app.post("/api/dispatches", operation_id="start_dispatch", status_code=202)
def start_dispatch(body: StartDispatch) -> StartDispatch:
    """Start a dispatch of up to N applications at once, unless a run is going."""
    start_in_background(dispatch_and_log, body)
    return body


@app.post("/api/evaluations", operation_id="start_evaluation", status_code=202)
def start_evaluation(body: StartEvaluation) -> StartEvaluation:
    """Start an evaluation of a labelled set, unless a run is going."""
    start_in_background(evaluate_and_log, body)
    return body


@app.post(
    "/api/applications/{application_id}/resume",
    operation_id="resume_application",
    status_code=202,
)
def resume_application(
    application_id: str, background: BackgroundTasks
) -> dict[str, str]:
    """Pick an application back up if its thread is waiting at a saved sign-off."""
    background.add_task(resume_and_log, application_id)
    return {"application_id": application_id}


if __name__ == "__main__":
    load_dotenv(override=True)
    address = urlparse(settings.agent_url())
    if not (address.hostname and address.port):
        raise SystemExit("RESUMESCREENER_AGENT needs a host and a port")
    uvicorn.run(app, host=address.hostname, port=address.port)
