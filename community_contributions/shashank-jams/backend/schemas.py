"""The API's request and response shapes."""

from typing import Literal

from pydantic import BaseModel, Field

Status = Literal[
    "waiting",
    "in_progress",
    "waiting_for_sign_off",
    "decided",
    "left_for_recruiter",
]
Decision = Literal["approve", "reject", "hold"]
Outcome = Literal["pass", "fail", "unclear"]


class Answer(BaseModel):
    question_id: str
    answer: str


class Link(BaseModel):
    type: str
    url: str


class Rating(BaseModel):
    rating: int = Field(ge=0, le=5)
    evidence: str


class Knockouts(BaseModel):
    K1: Outcome
    K2: Outcome
    K3: Outcome
    K4: Outcome


class Ratings(BaseModel):
    C1: Rating
    C2: Rating
    C3: Rating
    C4: Rating
    C5: Rating
    C6: Rating
    C7: Rating
    C8: Rating


class Screen(BaseModel):
    """A screen in the shape of rubric section 8, as the agent submits it."""

    knockouts: Knockouts
    ratings: Ratings
    hold_reasons: list[str]
    decision: Decision
    reference: list[str]
    rationale: str = Field(min_length=1)


class StoredScreen(Screen):
    score: float
    requires_sign_off: bool


class SignOff(BaseModel):
    recruiter_id: str
    at: str


class ApplicationSummary(BaseModel):
    application_id: str
    submitted_on: str
    status: Status
    attempts: int
    decision: Decision | None
    score: float | None


class Application(BaseModel):
    application_id: str
    requisition_id: str
    submitted_on: str
    status: Status
    attempts: int
    max_attempts: int
    screening_answers: list[Answer]
    resume_text: str
    cover_letter: str
    links: list[Link]
    screen: StoredScreen | None
    sign_off: SignOff | None
    released_at: str | None


class PreviousApplication(BaseModel):
    application_id: str
    requisition_id: str
    title: str
    applied_on: str
    stage_reached: str
    outcome: str
    reason_code: str


class Recruiter(BaseModel):
    recruiter_id: str
    name: str
    role: str
    can_sign_off_rejections: bool


class Question(BaseModel):
    question_id: str
    text: str


class ScreeningInput(BaseModel):
    """What the agent screens: no source, candidate id or contact record."""

    application_id: str
    submitted_on: str
    requisition_title: str
    sponsorship_available: bool
    screening_questions: list[Question]
    screening_answers: list[Answer]
    resume_text: str
    cover_letter: str
    links: list[Link]


class StartScreening(BaseModel):
    thread_id: str = Field(min_length=1)


class FailScreening(BaseModel):
    error: str = Field(min_length=1)


StepKind = Literal["start", "tool_call", "tool_result", "reply", "error", "read"]


class NewStep(BaseModel):
    kind: StepKind
    detail: str


class Step(NewStep):
    step_id: int
    at: str


class ScoreResult(BaseModel):
    score: float


class SignOffRequest(BaseModel):
    recruiter_id: str


class Instructions(BaseModel):
    queue: str
    screen: str


class Section(BaseModel):
    section_id: str
    title: str
    document: str
    text: str


class Todo(BaseModel):
    application_id: str
    state: Literal["to_do", "in_progress", "done", "left_for_recruiter"]


class Run(BaseModel):
    run_id: str
    cap: int
    started_at: str
    finished_at: str | None
    todos: list[Todo]
    summary: str | None
    started: list[str]
    to_screen: list[str]


class StartRun(BaseModel):
    cap: int = Field(ge=1)


class UpdateTodos(BaseModel):
    todos: list[Todo]


class FinishRun(BaseModel):
    summary: str = Field(min_length=1)
