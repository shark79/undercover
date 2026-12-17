"""The agent's service, its entry point beside the CLI: uv run -m agent.service.

The backend calls it to start a dispatch, and once a sign-off is saved, to pick that
application back up. It listens on the address in RESUMESCREENER_AGENT, the one the
backend calls.
"""

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlparse

import uvicorn
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException

from agent import checkpoints, dispatcher, screener
from backend import settings
from backend.schemas import StartDispatch

log = logging.getLogger("uvicorn.error")
# Held for as long as a dispatch runs: a second start finds it taken and gets a 409.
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


def dispatch_and_log(at_once: int) -> None:
    """Run a dispatch, log how it ended, and free the busy flag whatever happens.

    `run_dispatch` stops any run a kill left running before it starts its own.
    """
    try:
        run = dispatcher.run_dispatch(at_once, skip=resuming)
        log.info("Dispatch %s: %s", run.get("number"), run.get("summary"))
    except Exception:
        log.exception("The dispatch failed")
    finally:
        running.release()


@app.post("/api/dispatches", operation_id="start_dispatch", status_code=202)
def start_dispatch(body: StartDispatch) -> StartDispatch:
    """Start a dispatch of up to N applications at once, unless one is running."""
    if not running.acquire(blocking=False):
        raise HTTPException(409, "A dispatch is already running")
    thread = threading.Thread(
        target=dispatch_and_log, args=(body.at_once,), daemon=True
    )
    try:
        thread.start()
    except BaseException:
        running.release()
        raise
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
