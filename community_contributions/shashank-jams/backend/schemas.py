"""The API's request and response shapes."""

from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["waiting", "in_progress", "waiting_for_sign_off", "decided"]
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
    decision: Decision | None
    score: float | None


class Application(BaseModel):
    application_id: str
    requisition_id: str
    submitted_on: str
    status: Status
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
