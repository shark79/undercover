"""The ResumeScreener backend."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, RowMapping

from backend import agent_service, db, documents, evaluations, months, scoring
from backend.schemas import (
    AT_ONCE_MESSAGE,
    Answer,
    Application,
    ApplicationSummary,
    CountMonths,
    Evaluation,
    EvaluationDetail,
    FailScreening,
    FinishRun,
    Instructions,
    ItemScores,
    ModelCall,
    Months,
    NewStep,
    PreviousApplication,
    Ratings,
    RecordModelCall,
    RecordWork,
    Recruiter,
    Run,
    RunApplication,
    ScoreResult,
    Screen,
    ScreeningInput,
    Section,
    SignOff,
    SignOffRequest,
    StartDispatch,
    StartEvaluation,
    StartRun,
    StartScreening,
    Step,
    StoppedRuns,
    StoredScreen,
)

INSTRUCTIONS = Path(__file__).resolve().parent / "instructions"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    db.init()
    yield


app = FastAPI(title="ResumeScreener", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def refuse_invalid(request: Request, error: RequestValidationError):
    """Answer a refused start with a readable message; leave other refusals as is."""
    starts = request.url.path in ("/api/dispatches", "/api/evaluations")
    if starts and any(e["loc"][-1] == "at_once" for e in error.errors()):
        return JSONResponse({"detail": AT_ONCE_MESSAGE}, status_code=422)
    return await request_validation_exception_handler(request, error)


def row_for(conn: Connection, application_id: str) -> RowMapping:
    """Return an application's row, or raise 404."""
    row = db.one_row(
        conn, "SELECT * FROM applications WHERE application_id = :id", id=application_id
    )
    if row is None:
        raise HTTPException(404, f"No application {application_id}")
    return row


def locked_row(conn: Connection, application_id: str) -> RowMapping:
    """Return an application's row locked until commit, or raise 404.

    For a write that checks the row first: a second request on the same
    application waits, then reads what the first wrote. Other applications never
    wait. SQLite has no row locks; its BEGIN IMMEDIATE takes the whole file.
    """
    if db.on_postgres(conn):
        sql = "SELECT * FROM applications WHERE application_id = :id FOR UPDATE"
    else:
        sql = "SELECT * FROM applications WHERE application_id = :id"
    row = db.one_row(conn, sql, id=application_id)
    if row is None:
        raise HTTPException(404, f"No application {application_id}")
    return row


def screen_for(conn: Connection, application_id: str) -> StoredScreen | None:
    """Return an application's screen, if it has one."""
    row = db.one_row(
        conn, "SELECT record FROM screens WHERE application_id = :id", id=application_id
    )
    return StoredScreen.model_validate_json(row["record"]) if row else None


def months_for(conn: Connection, application_id: str) -> Months | None:
    """Return an application's months count, if it has one."""
    row = db.one_row(
        conn, "SELECT record FROM months WHERE application_id = :id", id=application_id
    )
    return Months.model_validate_json(row["record"]) if row else None


def signed_off(conn: Connection, application_id: str) -> RowMapping | None:
    """Return an application's sign-off, if it has one."""
    return db.one_row(
        conn,
        "SELECT recruiter_id, at FROM sign_offs WHERE application_id = :id",
        id=application_id,
    )


def recruiter_name(recruiter_id: str) -> str:
    """Return a recruiter's name."""
    return next(r["name"] for r in db.recruiters() if r["recruiter_id"] == recruiter_id)


def require_status(row: RowMapping, status: str) -> None:
    """Refuse with 409 unless the application has this status."""
    if row["status"] != status:
        raise HTTPException(
            409, f"{row['application_id']} is {row['status']}, not {status}"
        )


def set_status(conn: Connection, application_id: str, status: str) -> None:
    """Move an application to a new status."""
    db.write(
        conn,
        "UPDATE applications SET status = :status WHERE application_id = :id",
        status=status,
        id=application_id,
    )


def requires_sign_off(screen: Screen) -> bool:
    """A reject needs sign-off, except when the screening answers fail K4."""
    settings = db.company()
    if screen.decision != "reject" or not settings["rejection_requires_sign_off"]:
        return False
    if screen.knockouts.K4 == "fail":
        return settings["knockout_answer_rejection_requires_sign_off"]
    return True


def worked_out(
    screen: Screen, answers: list[Answer], counted: Months | None
) -> str | None:
    """Say which knock-out differs from what the backend works out, if one does:
    K4 from the screening answers, K1 and K2 from the months count."""
    expected = scoring.k4(answers)
    if expected != screen.knockouts.K4:
        return f"K4 is {expected} from the screening answers, not {screen.knockouts.K4}"
    if counted is None:
        return "K1 and K2 have no months count yet; count the months first"
    for knockout in ("K1", "K2"):
        result = getattr(counted, knockout).result
        given = getattr(screen.knockouts, knockout)
        if result != given:
            return f"{knockout} is {result} from the months count, not {given}"
    return None


def refusal(
    screen: Screen, answers: list[Answer], counted: Months | None, score: float
) -> str | None:
    """Say why a screen breaks the rubric's fixed rules, if it does."""
    if reason := worked_out(screen, answers, counted):
        return reason
    knockouts = screen.knockouts.model_dump().values()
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


def application(conn: Connection, application_id: str) -> Application:
    """Return an application in full, with its screen and sign-off."""
    row = row_for(conn, application_id)
    record = json.loads(row["record"])
    sign_off = signed_off(conn, application_id)
    return Application(
        application_id=application_id,
        requisition_id=record["requisition_id"],
        submitted_on=row["submitted_on"],
        status=row["status"],
        attempts=row["attempts"],
        max_attempts=db.MAX_ATTEMPTS,
        run_id=row["run_id"],
        thread_id=row["thread_id"],
        screening_answers=record["screening_answers"],
        resume_text=record["resume"]["text"],
        cover_letter=record["cover_letter"],
        links=record["links"],
        screen=screen_for(conn, application_id),
        months=months_for(conn, application_id),
        sign_off=SignOff(
            **dict(sign_off), name=recruiter_name(sign_off["recruiter_id"])
        )
        if sign_off
        else None,
        released_at=row["released_at"],
        copy_of=row["copy_of"],
    )


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/applications", operation_id="list_applications")
def list_applications() -> list[ApplicationSummary]:
    """List the queue in order, with where each application stands."""
    with db.reader() as conn:
        rows = db.all_rows(
            conn,
            "SELECT application_id, submitted_on, status, attempts, run_id, thread_id"
            " FROM applications WHERE copy_of IS NULL"
            " ORDER BY submitted_on, application_id",
        )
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
    with db.reader() as conn:
        return application(conn, application_id)


@app.get(
    "/api/applications/{application_id}/history",
    operation_id="get_candidate_history",
)
def get_candidate_history(application_id: str) -> list[PreviousApplication]:
    """Return the candidate's earlier applications, without contact details."""
    with db.reader() as conn:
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
    with db.reader() as conn:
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


def in_progress_in(conn: Connection, run_id: str, besides: str = "") -> list[str]:
    """Return the run's in-progress applications that hold one of its slots.

    Those with no screen yet (a screened one needs no model and no slot to be
    released) and not parked, leaving out `besides`: the application the check is
    for, so a retry is never refused by its own count.
    """
    rows = db.all_rows(
        conn,
        "SELECT application_id FROM applications"
        " WHERE run_id = :run_id AND status = 'in_progress' AND parked = 0"
        " AND application_id <> :besides"
        " AND application_id NOT IN (SELECT application_id FROM screens)",
        run_id=run_id,
        besides=besides,
    )
    return [r["application_id"] for r in rows]


def require_room(conn: Connection, run: RowMapping, application_id: str) -> None:
    """Refuse with 409 when the run's other applications fill its N slots.

    Call it with the run locked (`running_run`), so a run's starts count in turn.
    """
    busy = in_progress_in(conn, run["run_id"], application_id)
    if len(busy) >= run["at_once"]:
        raise HTTPException(
            409,
            f"{len(busy)} applications are being screened;"
            f" this run allows {run['at_once']} at once",
        )


def require_belongs(row: RowMapping, run: RowMapping) -> None:
    """Refuse with 409 a copy outside its own evaluation, or a queue one inside it."""
    owns = row["run_id"] == run["run_id"]
    if row["copy_of"] is not None and not owns:
        raise HTTPException(
            409, f"{row['application_id']} is a copy; only its own evaluation runs it"
        )
    if row["copy_of"] is None and run["kind"] == "evaluation":
        raise HTTPException(
            409,
            f"{row['application_id']} is a queue application; evaluations run copies",
        )


def begin(
    conn: Connection, application_id: str, thread_id: str, run_id: str | None
) -> Application:
    """Move a waiting application to in progress, for a run or alone."""
    require_status(locked_row(conn, application_id), "waiting")
    db.write(
        conn,
        "UPDATE applications SET status = 'in_progress', run_id = :run_id,"
        " thread_id = :thread_id, parked = 0 WHERE application_id = :id",
        run_id=run_id,
        thread_id=thread_id,
        id=application_id,
    )
    db.add_step(conn, application_id, "start", f"Started screening, thread {thread_id}")
    return application(conn, application_id)


@app.post("/api/applications/{application_id}/start", operation_id="start_screening")
def start_screening(application_id: str, body: StartScreening) -> Application:
    """Move a waiting application to in progress, outside any run."""
    with db.connection() as conn:
        if locked_row(conn, application_id)["copy_of"]:
            raise HTTPException(
                409, f"{application_id} is a copy; only its own evaluation runs it"
            )
        return begin(conn, application_id, body.thread_id, None)


@app.post(
    "/api/runs/{run_id}/applications/{application_id}/start",
    operation_id="start_run_screening",
)
def start_run_screening(
    run_id: str, application_id: str, body: StartScreening
) -> Application:
    """Move a waiting application to in progress in a run, up to its N at once."""
    with db.connection() as conn:
        row = locked_row(conn, application_id)
        run = running_run(conn, run_id)
        require_belongs(row, run)
        require_room(conn, run, application_id)
        return begin(conn, application_id, body.thread_id, run_id)


@app.post(
    "/api/runs/{run_id}/applications/{application_id}/carry-on",
    operation_id="carry_on_in_run",
)
def carry_on_in_run(run_id: str, application_id: str) -> Application:
    """Move an application left in progress in a run into this run, up to its N."""
    with db.connection() as conn:
        row = locked_row(conn, application_id)
        run = running_run(conn, run_id)
        require_belongs(row, run)
        require_status(row, "in_progress")
        if row["run_id"] is None:
            raise HTTPException(
                409,
                f"{application_id} was screened alone; its own command carries it on",
            )
        if not screen_for(conn, application_id):
            require_room(conn, run, application_id)
        if row["run_id"] != run_id or row["parked"]:
            db.write(
                conn,
                "UPDATE applications SET run_id = :run_id, parked = 0"
                " WHERE application_id = :id",
                run_id=run_id,
                id=application_id,
            )
            db.add_step(
                conn, application_id, "carry_on", f"Carried on in run {run['number']}"
            )
        return application(conn, application_id)


@app.post(
    "/api/runs/{run_id}/applications/{application_id}/park",
    operation_id="park_screening",
)
def park_screening(run_id: str, application_id: str) -> Application:
    """Free an in-progress application's slot: it stays for the next dispatch."""
    with db.connection() as conn:
        row = locked_row(conn, application_id)
        running_run(conn, run_id)
        require_status(row, "in_progress")
        if row["run_id"] != run_id:
            raise HTTPException(409, f"{application_id} is not in run {run_id}")
        db.write(
            conn,
            "UPDATE applications SET parked = 1 WHERE application_id = :id",
            id=application_id,
        )
        db.add_step(
            conn,
            application_id,
            "parked",
            "Still rate limited or timing out; left in progress for the next dispatch",
        )
        return application(conn, application_id)


@app.post("/api/applications/{application_id}/fail", operation_id="fail_screening")
def fail_screening(application_id: str, body: FailScreening) -> Application:
    """Record a failed screen: back to waiting, or left for a recruiter at two."""
    with db.connection() as conn:
        require_status(locked_row(conn, application_id), "in_progress")
        if screen_for(conn, application_id):
            raise HTTPException(
                409, f"{application_id} is screened; it is never failed"
            )
        db.fail_attempt(conn, application_id, body.error)
        return application(conn, application_id)


@app.post("/api/applications/{application_id}/steps", operation_id="record_step")
def record_step(application_id: str, body: NewStep) -> Step:
    """Record one step the agent took on an application."""
    with db.connection() as conn:
        row_for(conn, application_id)
        return Step(**db.add_step(conn, application_id, body.kind, body.detail))


@app.get("/api/applications/{application_id}/steps", operation_id="list_steps")
def list_steps(application_id: str) -> list[Step]:
    """List the steps taken on an application, oldest first."""
    with db.reader() as conn:
        row_for(conn, application_id)
        rows = db.all_rows(
            conn,
            "SELECT * FROM steps WHERE application_id = :id ORDER BY step_id",
            id=application_id,
        )
        return [Step(**dict(r)) for r in rows]


def known(conn: Connection, application_id: str, run_id: str | None) -> None:
    """Raise 404 unless the application, and the run if there is one, exist."""
    row_for(conn, application_id)
    if run_id is not None:
        run_for(conn, run_id)


@app.post("/api/model-calls", operation_id="record_model_call")
def record_model_call(body: RecordModelCall) -> ModelCall:
    """Record one model call's tokens, cost and seconds, on a run or alone."""
    with db.connection() as conn:
        known(conn, body.application_id, body.run_id)
        stored = ModelCall(**body.model_dump(), at=db.now())
        db.write(
            conn,
            "INSERT INTO model_calls (application_id, run_id, at, input_tokens,"
            " output_tokens, cost, seconds) VALUES (:application_id, :run_id, :at,"
            " :input_tokens, :output_tokens, :cost, :seconds)",
            **stored.model_dump(),
        )
        return stored


@app.post("/api/work", operation_id="record_work")
def record_work(body: RecordWork) -> RecordWork:
    """Record one span of the agent's work on an application, on a run or alone."""
    with db.connection() as conn:
        known(conn, body.application_id, body.run_id)
        db.write(
            conn,
            "INSERT INTO work (application_id, run_id, started_at, finished_at)"
            " VALUES (:application_id, :run_id, :started_at, :finished_at)",
            **body.model_dump(),
        )
        return body


@app.post("/api/score", operation_id="calculate_score")
def calculate_score(body: Ratings) -> ScoreResult:
    """Work out the score from the eight ratings, as the rubric does."""
    return ScoreResult(score=scoring.score(scoring.ratings_of(body.model_dump())))


@app.post("/api/applications/{application_id}/months", operation_id="calculate_months")
def calculate_months(application_id: str, body: CountMonths) -> Months:
    """Count K1 and K2 months from the labelled roles, and store the count."""
    with db.connection() as conn:
        row = locked_row(conn, application_id)
        if screen_for(conn, application_id):
            stored = months_for(conn, application_id)
            if stored is None or stored.roles != body.roles:
                raise HTTPException(
                    409, f"{application_id} is screened; its count can't change"
                )
            return stored
        require_status(row, "in_progress")
        counts = months.count_months(body.roles, row["submitted_on"])
        counted = Months(roles=body.roles, **counts)
        db.write(
            conn, "DELETE FROM months WHERE application_id = :id", id=application_id
        )
        db.write(
            conn,
            "INSERT INTO months (application_id, record, created_at)"
            " VALUES (:id, :record, :at)",
            id=application_id,
            record=counted.model_dump_json(),
            at=db.now(),
        )
        return counted


@app.post("/api/applications/{application_id}/screen", operation_id="submit_screen")
def submit_screen(application_id: str, body: Screen) -> Application:
    """Record the agent's screen; the backend adds the score and sign-off."""
    with db.connection() as conn:
        row = locked_row(conn, application_id)
        recorded = screen_for(conn, application_id)
        if recorded:
            if Screen(**recorded.model_dump()) != body:
                raise HTTPException(
                    409, f"{application_id} is screened; a different screen is refused"
                )
            return application(conn, application_id)
        if row["copy_of"]:
            db.lock_run(conn, row["run_id"], share=True)
            evaluation = run_for(conn, row["run_id"])
            if evaluation["status"] != "running":
                raise HTTPException(
                    409,
                    f"{application_id} belongs to a {evaluation['status']} evaluation;"
                    " it is not screened",
                )
        require_status(row, "in_progress")
        answers = json.loads(row["record"])["screening_answers"]
        score = scoring.score(scoring.ratings_of(body.ratings.model_dump()))
        counted = months_for(conn, application_id)
        reason = refusal(body, [Answer(**a) for a in answers], counted, score)
        if reason:
            raise HTTPException(422, reason)
        stored = StoredScreen(
            **body.model_dump(),
            score=score,
            requires_sign_off=requires_sign_off(body),
        )
        db.write(
            conn,
            "INSERT INTO screens (application_id, record, created_at)"
            " VALUES (:id, :record, :at)",
            id=application_id,
            record=stored.model_dump_json(),
            at=db.now(),
        )
        db.write(
            conn,
            "UPDATE applications SET parked = 0 WHERE application_id = :id",
            id=application_id,
        )
        if stored.requires_sign_off:
            set_status(conn, application_id, "waiting_for_sign_off")
        elif stored.decision == "hold":
            set_status(conn, application_id, "decided")
        return application(conn, application_id)


@app.post(
    "/api/applications/{application_id}/sign-off", operation_id="sign_off_rejection"
)
def sign_off_rejection(
    application_id: str, body: SignOffRequest, background: BackgroundTasks
) -> Application:
    """Record a recruiter's sign-off on a rejection, for the agent to release."""
    recruiter = next(
        (r for r in db.recruiters() if r["recruiter_id"] == body.recruiter_id), None
    )
    if recruiter is None:
        raise HTTPException(404, f"No recruiter {body.recruiter_id}")
    if not recruiter["can_sign_off_rejections"]:
        raise HTTPException(403, f"{body.recruiter_id} can't sign off rejections")
    with db.connection() as conn:
        row = locked_row(conn, application_id)
        if row["copy_of"]:
            raise HTTPException(
                409, f"{application_id} is a copy; it can't be signed off"
            )
        require_status(row, "waiting_for_sign_off")
        db.write(
            conn,
            "INSERT INTO sign_offs (application_id, recruiter_id, at)"
            " VALUES (:id, :recruiter_id, :at)",
            id=application_id,
            recruiter_id=body.recruiter_id,
            at=db.now(),
        )
        set_status(conn, application_id, "in_progress")
        signed = application(conn, application_id)
    background.add_task(agent_service.resume_after_sign_off, application_id)
    return signed


@app.post("/api/applications/{application_id}/release", operation_id="release_decision")
def release_decision(application_id: str) -> Application:
    """Record a final approve or reject as released, once; nothing is sent."""
    with db.connection() as conn:
        row = locked_row(conn, application_id)
        if row["released_at"]:
            return application(conn, application_id)
        screen = screen_for(conn, application_id)
        if screen is None or screen.decision == "hold":
            raise HTTPException(409, "Only a screened approve or reject is released")
        require_status(row, "in_progress")
        signed = signed_off(conn, application_id)
        if screen.requires_sign_off and not signed:
            raise HTTPException(409, "This rejection needs a recruiter's sign-off")
        db.write(
            conn,
            "UPDATE applications SET released_at = :at, status = 'decided'"
            " WHERE application_id = :id",
            at=db.now(),
            id=application_id,
        )
        db.add_step(conn, application_id, "release", released(screen, signed))
        return application(conn, application_id)


def released(screen: StoredScreen, signed: RowMapping | None) -> str:
    """Word a release step."""
    detail = f"Released the {screen.decision}"
    if signed:
        who = signed["recruiter_id"]
        detail += f", signed off by {who} {recruiter_name(who)} at {signed['at']}"
    return detail


@app.get("/api/sections/{section_id}", operation_id="read_section")
def read_section(section_id: str) -> Section:
    """Return one numbered section of the rubric or the job description."""
    section = next(
        (s for s in documents.all_sections() if s.section_id == section_id), None
    )
    if section is None:
        raise HTTPException(404, f"No section {section_id}")
    return section


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Return the agent's instructions, read only."""
    return Instructions(screen=(INSTRUCTIONS / "screen.md").read_text(encoding="utf-8"))


def run_for(conn: Connection, run_id: str) -> RowMapping:
    """Return a run's row, or raise 404."""
    row = db.one_row(conn, "SELECT * FROM runs WHERE run_id = :run_id", run_id=run_id)
    if row is None:
        raise HTTPException(404, f"No run {run_id}")
    return row


def running_run(conn: Connection, run_id: str) -> RowMapping:
    """Return a run that is running, locked until commit; refuse with 409 if not.

    The lock comes before the check, so the run can't finish or stop between them.
    A write that also checks an application locks the application first.
    """
    db.lock_run(conn, run_id)
    row = run_for(conn, run_id)
    if row["status"] != "running":
        raise HTTPException(409, f"Run {run_id} is {row['status']}, not running")
    return row


def run_out(conn: Connection, run_id: str) -> Run:
    """Return a run as the API shows it, with its applications' cost and time."""
    row = dict(run_for(conn, run_id))
    cost = db.cost_by_application(conn, run_id)
    spans = db.work_spans(conn, run_id)
    seconds = db.seconds_by_application(spans)
    members = db.all_rows(
        conn,
        "SELECT application_id, status FROM applications WHERE run_id = :run_id"
        " ORDER BY submitted_on, application_id",
        run_id=run_id,
    )
    return Run(
        **{k: v for k, v in row.items() if k not in ("set_name", "tiny")},
        set=row["set_name"],
        tiny=None if row["tiny"] is None else bool(row["tiny"]),
        applications=[
            RunApplication(
                application_id=m["application_id"],
                status=m["status"],
                cost=cost.get(m["application_id"], 0),
                seconds=seconds.get(m["application_id"], 0),
            )
            for m in members
        ],
        cost=sum(cost.values()),
        seconds=db.elapsed(spans),
    )


def run_summary(conn: Connection, run_id: str) -> str:
    """Write a run's summary from the records: no model writes it."""
    rows = db.all_rows(
        conn,
        "SELECT a.application_id, a.status, s.record FROM applications a"
        " LEFT JOIN screens s ON s.application_id = a.application_id"
        " WHERE a.run_id = :run_id ORDER BY a.submitted_on, a.application_id",
        run_id=run_id,
    )
    decisions = [json.loads(r["record"])["decision"] for r in rows if r["record"]]
    lines = [
        f"Approved {decisions.count('approve')}, rejected {decisions.count('reject')},"
        f" held {decisions.count('hold')}."
    ]
    unscreened = [r["application_id"] for r in rows if not r["record"]]
    for label, status, ids in (
        ("Waiting for a sign-off", "waiting_for_sign_off", None),
        ("Left for a recruiter", "left_for_recruiter", None),
        ("Back in the queue", "waiting", None),
        ("Still in progress", "in_progress", unscreened),
    ):
        named = [
            r["application_id"]
            for r in rows
            if r["status"] == status and (ids is None or r["application_id"] in ids)
        ]
        if named:
            lines.append(f"{label}: {', '.join(named)}.")
    return " ".join(lines)


@app.post("/api/runs", operation_id="start_run")
def start_run(body: StartRun) -> Run:
    """Start a dispatch or an evaluation, with its copies; one run at a time."""
    with db.connection() as conn:
        db.lock_run_starts(conn)
        if db.one_row(conn, "SELECT 1 FROM runs WHERE status = 'running'"):
            raise HTTPException(409, "A run is running")
        run_id = uuid4().hex
        db.write(
            conn,
            "INSERT INTO runs (run_id, number, kind, at_once, set_name, tiny, model,"
            " effort, status, started_at)"
            " SELECT :run_id, COALESCE(MAX(number), 0) + 1, :kind, :at_once, :set,"
            " :tiny, :model, :effort, 'running', :at FROM runs",
            run_id=run_id,
            kind=body.kind,
            at_once=body.at_once,
            set=body.set,
            tiny=None if body.tiny is None else int(body.tiny),
            model=body.model,
            effort=body.effort,
            at=db.now(),
        )
        if body.set is not None and body.tiny is not None:
            number = run_for(conn, run_id)["number"]
            evaluations.copy_set(conn, run_id, number, body.set, body.tiny)
        return run_out(conn, run_id)


@app.post("/api/dispatches", operation_id="start_dispatch", status_code=202)
def start_dispatch(body: StartDispatch) -> StartDispatch:
    """Ask the agent's service to start a dispatch of up to N applications at once."""
    return agent_service.start_dispatch(body.at_once)


@app.post("/api/evaluations", operation_id="start_evaluation", status_code=202)
def start_evaluation(body: StartEvaluation) -> StartEvaluation:
    """Ask the agent's service to start an evaluation of a labelled set."""
    return agent_service.start_evaluation(body)


def evaluation_out(conn: Connection, run_id: str) -> tuple[Evaluation, list]:
    """Return an evaluation with its measures, and its rows, or raise 404."""
    run = run_out(conn, run_id)
    if run.kind != "evaluation" or run.set is None:
        raise HTTPException(404, f"No evaluation {run_id}")
    measured, rows = evaluations.score_evaluation(conn, run)
    return Evaluation(**run.model_dump(), measures=measured), rows


@app.get("/api/evaluations", operation_id="list_evaluations")
def list_evaluations() -> list[Evaluation]:
    """List the evaluations, newest first, with their measures."""
    with db.reader() as conn:
        ids = db.all_rows(
            conn,
            "SELECT run_id FROM runs WHERE kind = 'evaluation' ORDER BY number DESC",
        )
        return [evaluation_out(conn, r["run_id"])[0] for r in ids]


@app.get("/api/evaluations/{run_id}", operation_id="get_evaluation")
def get_evaluation(run_id: str) -> EvaluationDetail:
    """Return one evaluation: its measures, and each application's rows."""
    with db.reader() as conn:
        evaluation, rows = evaluation_out(conn, run_id)
        return EvaluationDetail(**evaluation.model_dump(), rows=rows)


@app.get("/api/evaluations/{run_id}/item_scores", operation_id="get_item_scores")
def get_item_scores(run_id: str) -> ItemScores:
    """Return an evaluation's score numbers for the service's Langfuse experiment."""
    with db.reader() as conn:
        evaluation, rows = evaluation_out(conn, run_id)
        return evaluations.item_scores(
            evaluation.measures, rows, evaluation.client_retries
        )


@app.post("/api/runs/stop-running", operation_id="stop_running_runs")
def stop_running_runs() -> StoppedRuns:
    """Mark every run still running as stopped, as one left by a kill is."""
    with db.connection() as conn:
        ids = db.all_rows(conn, "SELECT run_id FROM runs WHERE status = 'running'")
        db.write(conn, "UPDATE runs SET status = 'stopped' WHERE status = 'running'")
        return StoppedRuns(count=len(ids))


@app.get("/api/runs/latest-dispatch", operation_id="get_latest_dispatch")
def get_latest_dispatch() -> Run | None:
    """Return the newest dispatch, never an evaluation, or null when there is none."""
    with db.reader() as conn:
        row = db.one_row(
            conn,
            "SELECT run_id FROM runs WHERE kind = 'dispatch'"
            " ORDER BY number DESC LIMIT 1",
        )
        return run_out(conn, row["run_id"]) if row else None


@app.get("/api/runs/{run_id}", operation_id="get_run")
def get_run(run_id: str) -> Run:
    """Return one run, with its applications' cost and time."""
    with db.reader() as conn:
        return run_out(conn, run_id)


@app.get("/api/runs/{run_id}/work", operation_id="get_run_work")
def get_run_work(run_id: str) -> list[str]:
    """List what a run works: a dispatch's, or an evaluation's own copies."""
    with db.reader() as conn:
        if run_for(conn, run_id)["kind"] == "evaluation":
            rows = db.all_rows(
                conn,
                "SELECT application_id FROM applications WHERE run_id = :run_id"
                " AND copy_of IS NOT NULL AND status IN ('waiting', 'in_progress')"
                " ORDER BY copy_of",
                run_id=run_id,
            )
        else:
            rows = db.all_rows(
                conn,
                "SELECT application_id FROM applications WHERE copy_of IS NULL AND"
                " (status = 'waiting' OR (status = 'in_progress' AND run_id IN"
                " (SELECT run_id FROM runs WHERE kind = 'dispatch')))"
                " ORDER BY status = 'waiting', submitted_on, application_id",
            )
        return [r["application_id"] for r in rows]


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: str, body: FinishRun) -> Run:
    """Finish the run, writing its summary from the records."""
    with db.connection() as conn:
        running_run(conn, run_id)
        db.write(
            conn,
            "UPDATE runs SET status = 'finished', finished_at = :at,"
            " client_retries = :retries, summary = :summary WHERE run_id = :run_id",
            at=db.now(),
            retries=body.client_retries,
            summary=run_summary(conn, run_id),
            run_id=run_id,
        )
        return run_out(conn, run_id)
