"""The ResumeScreener backend."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException

from backend import db, scoring
from backend.schemas import (
    AbandonScreening,
    Answer,
    Application,
    ApplicationSummary,
    Document,
    NewStep,
    PreviousApplication,
    RatingValues,
    Recruiter,
    ScoreResult,
    Screen,
    ScreeningInput,
    SignOff,
    SignOffRequest,
    StartScreening,
    Step,
    StoredScreen,
)

DOCS = db.ROOT / "docs"
INSTRUCTIONS = Path(__file__).resolve().parent / "instructions.md"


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


def require_status(row: sqlite3.Row, status: str) -> None:
    """Refuse with 409 unless the application has this status."""
    if row["status"] != status:
        raise HTTPException(
            409, f"{row['application_id']} is {row['status']}, not {status}"
        )


def set_status(conn: sqlite3.Connection, application_id: str, status: str) -> None:
    """Move an application to a new status."""
    conn.execute(
        "UPDATE applications SET status = ? WHERE application_id = ?",
        (status, application_id),
    )


def requires_sign_off(screen: Screen) -> bool:
    """A reject needs sign-off, except when the screening answers fail K4."""
    settings = db.company()
    if screen.decision != "reject" or not settings["rejection_requires_sign_off"]:
        return False
    if screen.knockouts.K4 == "fail":
        return settings["knockout_answer_rejection_requires_sign_off"]
    return True


def refusal(screen: Screen, answers: list[Answer], score: float) -> str | None:
    """Say why a screen breaks the rubric's fixed rules, if it does."""
    expected = scoring.k4(answers)
    knockouts = screen.knockouts.model_dump().values()
    if expected != screen.knockouts.K4:
        return f"K4 is {expected} from the screening answers, not {screen.knockouts.K4}"
    if "unclear" in knockouts and screen.decision != "hold":
        return "An unclear knock-out is a hold"
    if screen.decision != "approve":
        return None
    meets_bar = (
        all(k == "pass" for k in knockouts)
        and not screen.hold_reasons
        and min(screen.ratings.C1.rating, screen.ratings.C3.rating)
        >= scoring.CRITICAL_BAR
        and score >= scoring.APPROVE_SCORE
    )
    if not meets_bar:
        return (
            "An approve needs no hold reason, every knock-out passed,"
            f" C1 and C3 at {scoring.CRITICAL_BAR} or more"
            f" and a score of {scoring.APPROVE_SCORE} or more; this scores {score}"
        )
    return None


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


@app.get(
    "/api/applications/{application_id}/screening-input",
    operation_id="get_screening_input",
)
def get_screening_input(application_id: str) -> ScreeningInput:
    """Return what the agent screens: the resume, the answers and the questions."""
    with db.connection() as conn:
        record = json.loads(row_for(conn, application_id)["record"])
    requisition = db.requisitions()[record["requisition_id"]]
    return ScreeningInput(
        application_id=application_id,
        submitted_on=record["submitted_on"],
        requisition_title=requisition["title"],
        sponsorship_available=requisition["work_authorization"][
            "sponsorship_available"
        ],
        screening_questions=requisition["screening_questions"],
        screening_answers=record["screening_answers"],
        resume_text=record["resume"]["text"],
        cover_letter=record["cover_letter"],
        links=record["links"],
    )


@app.post("/api/applications/{application_id}/start", operation_id="start_screening")
def start_screening(application_id: str, body: StartScreening) -> Application:
    """Move a waiting application to in progress."""
    with db.connection() as conn:
        require_status(row_for(conn, application_id), "waiting")
        set_status(conn, application_id, "in_progress")
        db.add_step(
            conn, application_id, "start", f"Started screening, thread {body.thread_id}"
        )
        return application(conn, application_id)


@app.post(
    "/api/applications/{application_id}/abandon", operation_id="abandon_screening"
)
def abandon_screening(application_id: str, body: AbandonScreening) -> Application:
    """Move an in-progress application back to waiting, recording the error."""
    with db.connection() as conn:
        require_status(row_for(conn, application_id), "in_progress")
        set_status(conn, application_id, "waiting")
        db.add_step(conn, application_id, "error", body.error)
        return application(conn, application_id)


@app.post("/api/applications/{application_id}/steps", operation_id="record_step")
def record_step(application_id: str, body: NewStep) -> Step:
    """Record one step the agent took on an application."""
    with db.connection() as conn:
        row_for(conn, application_id)
        db.add_step(conn, application_id, body.kind, body.detail)
        step = conn.execute(
            "SELECT * FROM steps WHERE step_id = last_insert_rowid()"
        ).fetchone()
        return Step(**dict(step))


@app.get("/api/applications/{application_id}/steps", operation_id="list_steps")
def list_steps(application_id: str) -> list[Step]:
    """List the steps taken on an application, oldest first."""
    with db.connection() as conn:
        row_for(conn, application_id)
        rows = conn.execute(
            "SELECT * FROM steps WHERE application_id = ? ORDER BY step_id",
            (application_id,),
        ).fetchall()
        return [Step(**dict(r)) for r in rows]


@app.post("/api/score", operation_id="calculate_score")
def calculate_score(body: RatingValues) -> ScoreResult:
    """Work out the score from the eight ratings, as the rubric does."""
    return ScoreResult(score=scoring.score(body.model_dump()))


@app.post("/api/applications/{application_id}/screen", operation_id="submit_screen")
def submit_screen(application_id: str, body: Screen) -> Application:
    """Record the agent's screen; the backend adds the score and sign-off."""
    with db.connection() as conn:
        row = row_for(conn, application_id)
        require_status(row, "in_progress")
        answers = json.loads(row["record"])["screening_answers"]
        ratings = {c: r["rating"] for c, r in body.ratings.model_dump().items()}
        score = scoring.score(ratings)
        reason = refusal(body, [Answer(**a) for a in answers], score)
        if reason:
            raise HTTPException(422, reason)
        stored = StoredScreen(
            **body.model_dump(),
            score=score,
            requires_sign_off=requires_sign_off(body),
        )
        conn.execute(
            "INSERT INTO screens (application_id, record, created_at) VALUES (?, ?, ?)",
            (application_id, stored.model_dump_json(), db.now()),
        )
        status = "waiting_for_sign_off" if stored.requires_sign_off else "decided"
        set_status(conn, application_id, status)
        return application(conn, application_id)


@app.post(
    "/api/applications/{application_id}/sign-off", operation_id="sign_off_rejection"
)
def sign_off_rejection(application_id: str, body: SignOffRequest) -> Application:
    """Record a recruiter's sign-off on a rejection, making it final."""
    recruiter = next(
        (r for r in db.recruiters() if r["recruiter_id"] == body.recruiter_id), None
    )
    if recruiter is None:
        raise HTTPException(404, f"No recruiter {body.recruiter_id}")
    if not recruiter["can_sign_off_rejections"]:
        raise HTTPException(403, f"{body.recruiter_id} can't sign off rejections")
    with db.connection() as conn:
        require_status(row_for(conn, application_id), "waiting_for_sign_off")
        conn.execute(
            "INSERT INTO sign_offs (application_id, recruiter_id, at) VALUES (?, ?, ?)",
            (application_id, body.recruiter_id, db.now()),
        )
        set_status(conn, application_id, "decided")
        return application(conn, application_id)


@app.post("/api/applications/{application_id}/release", operation_id="release_decision")
def release_decision(application_id: str) -> Application:
    """Record a final approve or reject as released; nothing is sent."""
    with db.connection() as conn:
        row = row_for(conn, application_id)
        require_status(row, "decided")
        screen = screen_for(conn, application_id)
        if screen is None or screen.decision == "hold":
            raise HTTPException(409, "A hold is for a recruiter and is never released")
        if row["released_at"]:
            raise HTTPException(409, f"Released already, at {row['released_at']}")
        conn.execute(
            "UPDATE applications SET released_at = ? WHERE application_id = ?",
            (db.now(), application_id),
        )
        return application(conn, application_id)


@app.get("/api/job-description", operation_id="get_job_description")
def get_job_description() -> Document:
    """Return the job description the agent screens against."""
    return Document(text=(DOCS / "job_description.md").read_text(encoding="utf-8"))


@app.get("/api/rubric", operation_id="get_rubric")
def get_rubric() -> Document:
    """Return the screening rubric."""
    return Document(text=(DOCS / "screening_rubric.md").read_text(encoding="utf-8"))


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Document:
    """Return the agent's instructions, read only."""
    return Document(text=INSTRUCTIONS.read_text(encoding="utf-8"))
