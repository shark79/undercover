"""The ResumeScreener backend."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from backend import db
from backend.schemas import (
    Application,
    ApplicationSummary,
    PreviousApplication,
    Recruiter,
    SignOff,
    StoredScreen,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    db.init()
    yield


app = FastAPI(title="ResumeScreener", lifespan=lifespan)


def row_for(conn: sqlite3.Connection, application_id: str) -> sqlite3.Row:
    """Return an application's row, or raise 404."""
    row = conn.execute(
        "SELECT * FROM applications WHERE application_id = ?", (application_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No application {application_id}")
    return row


def screen_for(conn: sqlite3.Connection, application_id: str) -> StoredScreen | None:
    """Return an application's screen, if it has one."""
    row = conn.execute(
        "SELECT record FROM screens WHERE application_id = ?", (application_id,)
    ).fetchone()
    return StoredScreen.model_validate_json(row["record"]) if row else None


def application(conn: sqlite3.Connection, application_id: str) -> Application:
    """Return an application in full, with its screen and sign-off."""
    row = row_for(conn, application_id)
    record = json.loads(row["record"])
    sign_off = conn.execute(
        "SELECT recruiter_id, at FROM sign_offs WHERE application_id = ?",
        (application_id,),
    ).fetchone()
    return Application(
        application_id=application_id,
        requisition_id=record["requisition_id"],
        submitted_on=row["submitted_on"],
        status=row["status"],
        screening_answers=record["screening_answers"],
        resume_text=record["resume"]["text"],
        cover_letter=record["cover_letter"],
        links=record["links"],
        screen=screen_for(conn, application_id),
        sign_off=SignOff(**dict(sign_off)) if sign_off else None,
        released_at=row["released_at"],
    )


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/applications", operation_id="list_applications")
def list_applications() -> list[ApplicationSummary]:
    """List the queue in order, with where each application stands."""
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT application_id, submitted_on, status FROM applications"
            " ORDER BY submitted_on, application_id"
        ).fetchall()
        summaries = []
        for row in rows:
            screen = screen_for(conn, row["application_id"])
            summaries.append(
                ApplicationSummary(
                    **dict(row),
                    decision=screen.decision if screen else None,
                    score=screen.score if screen else None,
                )
            )
        return summaries


@app.get("/api/applications/{application_id}", operation_id="get_application")
def get_application(application_id: str) -> Application:
    """Return one application in full, with its screen and sign-off."""
    with db.connection() as conn:
        return application(conn, application_id)


@app.get(
    "/api/applications/{application_id}/history",
    operation_id="get_candidate_history",
)
def get_candidate_history(application_id: str) -> list[PreviousApplication]:
    """Return the candidate's earlier applications, without contact details."""
    with db.connection() as conn:
        record = json.loads(row_for(conn, application_id)["record"])
    return db.candidates()[record["candidate_id"]]["previous_applications"]


@app.get("/api/recruiters", operation_id="list_recruiters")
def list_recruiters() -> list[Recruiter]:
    """List the recruiters and whether each can sign off rejections."""
    return [Recruiter(**r) for r in db.recruiters()]
