"""The agent's service, its entry point beside the CLI: uv run -m agent.service.

The backend calls it once a sign-off is saved, and it picks that application back
up. It listens on the address in RESUMESCREENER_AGENT, the one the backend calls.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlparse

import uvicorn
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI

from agent import checkpoints, screener
from backend import settings

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Built once before any request: two resumes at once can't build two pools.
    checkpoints.checkpointer()
    yield


app = FastAPI(title="ResumeScreener Agent", lifespan=lifespan)


def resume_and_log(application_id: str) -> None:
    """Resume a signed-off application and log the line it ends on."""
    log.info(screener.resume_if_paused(application_id))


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
