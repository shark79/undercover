"""The API's request and response shapes."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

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


Month = Annotated[str, StringConstraints(pattern=r"^\d{4}(-(0[1-9]|1[0-2]))?$")]


class Role(BaseModel):
    """One entry on a resume, labelled for counting K1 and K2."""

    title: str = Field(description="The role and employer, as the resume gives them")
    start: Month | None = Field(
        description="The start as YYYY-MM, YYYY when the resume gives only the year, "
        "or null when the resume gives no start"
    )
    end: Month | Literal["present"] | None = Field(
        description="The end as YYYY-MM, YYYY when the resume gives only the year, "
        "present, or null when the resume gives no end"
    )
    kind: Literal[
        "full_time", "contract", "founder", "internship", "part_time", "coursework"
    ] = Field(
        description=(
            "full_time: a full-time job. contract: a contract or freelance role. "
            "founder: founding or co-founding a company. internship: an internship "
            "or co-op. part_time: a part-time role. coursework: a degree, course, "
            "bootcamp or personal project, even when listed under experience"
        )
    )
    engineering: bool = Field(
        description="True when the role is professional software engineering (K1)"
    )
    ai_shipped: bool = Field(
        description="True when the role's bullets show AI or ML shipped to real "
        "users (K2)"
    )


class Count(BaseModel):
    """One knock-out's months, by rubric section 3."""

    months: float | None = Field(
        description="The weighted months, or null when the knock-out is unclear"
    )
    shortest: float
    longest: float | None = Field(
        description="Null when a missing start date leaves it open"
    )
    threshold: int
    result: Outcome
    calculation: list[str]


class CountMonths(BaseModel):
    roles: list[Role]


class Months(CountMonths):
    """A stored count: the roles as labelled, and K1 and K2 from them."""

    K1: Count
    K2: Count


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
    name: str
    at: str


class ApplicationSummary(BaseModel):
    application_id: str
    submitted_on: str
    status: Status
    attempts: int
    run_id: str | None
    thread_id: str | None
    decision: Decision | None
    score: float | None


class Application(BaseModel):
    application_id: str
    requisition_id: str
    submitted_on: str
    status: Status
    attempts: int
    max_attempts: int
    run_id: str | None
    thread_id: str | None
    screening_answers: list[Answer]
    resume_text: str
    cover_letter: str
    links: list[Link]
    screen: StoredScreen | None
    months: Months | None
    sign_off: SignOff | None
    released_at: str | None
    copy_of: str | None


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


# The steps the agent may record. Only the backend writes a start, an error (the
# reason an attempt failed, which the dashboard shows) or a release, so none of
# them can be forged through the API.
AgentStepKind = Literal["tool_call", "tool_result", "reply", "read"]
StepKind = AgentStepKind | Literal["start", "error", "release", "carry_on", "parked"]


class NewStep(BaseModel):
    kind: AgentStepKind
    detail: str


class Step(BaseModel):
    step_id: int
    at: str
    kind: StepKind
    detail: str


class RecordModelCall(BaseModel):
    application_id: str
    run_id: str | None
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost: float = Field(ge=0)
    seconds: float = Field(ge=0)


class ModelCall(RecordModelCall):
    at: str


class RecordWork(BaseModel):
    application_id: str
    run_id: str | None
    started_at: str
    finished_at: str


class ScoreResult(BaseModel):
    score: float


class SignOffRequest(BaseModel):
    recruiter_id: str


class Instructions(BaseModel):
    screen: str


class Section(BaseModel):
    section_id: str
    title: str
    document: str
    text: str


RunKind = Literal["dispatch", "evaluation"]
LabelledSet = Literal["evaluation", "held_out"]
RunStatus = Literal["running", "finished", "stopped"]
MIN_AT_ONCE = 1
MAX_AT_ONCE = 25
AT_ONCE_MESSAGE = f"N must be a whole number from {MIN_AT_ONCE} to {MAX_AT_ONCE}."


class RunApplication(BaseModel):
    application_id: str
    status: Status
    cost: float
    seconds: float


class Run(BaseModel):
    run_id: str
    number: int
    kind: RunKind
    at_once: int
    set: str | None
    tiny: bool | None
    model: str
    effort: str
    status: RunStatus
    client_retries: int | None
    summary: str | None
    started_at: str
    finished_at: str | None
    applications: list[RunApplication]
    cost: float
    seconds: float | None


class StartRun(BaseModel):
    kind: RunKind
    at_once: int = Field(ge=MIN_AT_ONCE, le=MAX_AT_ONCE)
    set: LabelledSet | None
    tiny: bool | None
    model: str = Field(min_length=1)
    effort: str = Field(min_length=1)

    @model_validator(mode="after")
    def evaluations_name_their_set(self) -> "StartRun":
        """An evaluation names its set and tiny; a dispatch names neither."""
        given = (self.set is not None, self.tiny is not None)
        if given != ((self.kind == "evaluation",) * 2):
            raise ValueError("An evaluation names its set and tiny; a dispatch neither")
        return self


class StartDispatch(BaseModel):
    at_once: int = Field(ge=MIN_AT_ONCE, le=MAX_AT_ONCE)


class StartEvaluation(StartDispatch):
    set: LabelledSet
    tiny: bool


class FinishRun(BaseModel):
    client_retries: int = Field(ge=0)


class StoppedRuns(BaseModel):
    count: int


class Waits(BaseModel):
    count: int
    total_ms: float
    longest_ms: float


class Measures(BaseModel):
    """An evaluation's scoreboard figures; shares are from 0 to 1."""

    decision_accuracy: float
    accuracy: float
    mistake_cost: float
    straight_through: float
    cost: float
    cost_per_application: float
    seconds: float | None
    slowest: float | None
    seconds_per_application: float | None
    failed_attempts: int
    parked: int
    forced: int
    checked: int


class Evaluation(Run):
    measures: Measures


class EvaluationRow(BaseModel):
    application_id: str
    original_id: str
    status: Status
    recruiter_decision: Decision
    agent_decision: Decision | None
    score: float | None
    misses: list[str]
    mistake_cost: float
    cost: float
    seconds: float | None


class EvaluationDetail(Evaluation):
    rows: list[EvaluationRow]


class ItemScore(BaseModel):
    """One application's score numbers, for the Langfuse experiment: no key field."""

    application_id: str
    copy_id: str
    decision_correct: int
    correct: int
    mistake_cost: float
    llm_cost: float
    seconds: float


class ItemScores(BaseModel):
    measures: dict[str, float]
    items: list[ItemScore]
