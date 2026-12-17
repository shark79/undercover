"""Every tool of the screener. They call the backend and add no rules of their own.

Run state reaches a tool through `runtime`, from the context the agent was created
with. A refusal is raised, and the feedback middleware turns it into text.
"""

import json
from dataclasses import dataclass
from typing import Annotated, Any

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg, tool
from pydantic import ConfigDict

from agent import api
from backend.schemas import Ratings, Role, Screen


@dataclass
class ScreenerContext:
    """What a screener needs to know: its application, and its run (None if alone)."""

    application_id: str
    run_id: str | None


class SubmitScreen(Screen):
    """The screen, plus the runtime the model never sees."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    runtime: Annotated[ToolRuntime[ScreenerContext], InjectedToolArg]


def standing(application: dict[str, Any], unreleased: str) -> str:
    """Say where a screened application stands; `unreleased` words an unreleased one."""
    if application["status"] == "waiting_for_sign_off":
        return "waiting for sign-off"
    if application["screen"]["decision"] == "hold":
        return "a hold for a recruiter"
    return "released" if application["released_at"] else unreleased


@tool
def get_screening_input(runtime: ToolRuntime[ScreenerContext]) -> str:
    """Read the application: resume, screening answers, questions, cover letter."""
    return json.dumps(api.get_screening_input(runtime.context.application_id))


@tool
def get_candidate_history(runtime: ToolRuntime[ScreenerContext]) -> str:
    """Read the candidate's earlier applications to Company XYZ."""
    return json.dumps(api.get_candidate_history(runtime.context.application_id))


@tool
def read_sections(ids: list[str], runtime: ToolRuntime[ScreenerContext]) -> str:
    """Read sections of the rubric and the job description, all in one call."""
    sections = [api.read_section(i) for i in ids]
    for section in sections:
        step = {
            "kind": "read",
            "detail": f"{section['section_id']}: {section['title']}",
        }
        api.record_step(runtime.context.application_id, step)
    return "\n\n".join(s["text"] for s in sections)


@tool
def calculate_score(ratings: Ratings) -> str:
    """Work out the score from the eight ratings, each with its evidence."""
    return json.dumps(api.calculate_score(ratings.model_dump()))


@tool
def calculate_months(roles: list[Role], runtime: ToolRuntime[ScreenerContext]) -> str:
    """Count the K1 and K2 months from every entry on the resume, each labelled:
    roles, internships, part-time work, and courses or bootcamps listed as experience.
    """
    counted = api.calculate_months(
        runtime.context.application_id, [r.model_dump() for r in roles]
    )
    return json.dumps({k: counted[k] for k in ("K1", "K2")})


@tool(args_schema=SubmitScreen)
def submit_screen(runtime: ToolRuntime[ScreenerContext], **screen: Any) -> str:
    """Submit the screen. The backend adds the score and any sign-off needed."""
    application = api.submit_screen(
        runtime.context.application_id, Screen(**screen).model_dump()
    )
    stored = application["screen"]
    where = standing(application, "ready to release")
    return f"Accepted: {stored['decision']}, score {stored['score']:.1f}, {where}"


SCREENER_TOOLS = [
    get_screening_input,
    get_candidate_history,
    read_sections,
    calculate_months,
    calculate_score,
    submit_screen,
]

_RATING = '{"rating": 3, "evidence": "the resume line it rests on"}'
TOOL_EXAMPLES = {
    "get_screening_input": "get_screening_input()",
    "get_candidate_history": "get_candidate_history()",
    "read_sections": 'read_sections(ids=["rubric-3", "job-description-3"])',
    "calculate_months": (
        'calculate_months(roles=[{"title": "Engineer, Acme", "start": "2021-03", '
        '"end": "present", "kind": "full_time", "engineering": true, '
        '"ai_shipped": false}]), every entry on the resume, a missing date as null'
    ),
    "calculate_score": f"calculate_score(ratings={{C1: {_RATING}, C2: ..., C8: ...}}), "
    "all eight ratings, each with its evidence",
    "submit_screen": (
        'submit_screen(knockouts={"K1": "pass", "K2": "pass", "K3": "pass", '
        '"K4": "pass"}, ratings={C1: ..., C8: ...} as in calculate_score, '
        'hold_reasons=[], decision="approve", reference=["C1", "C3"], '
        'rationale="Two or three sentences citing ids.")'
    ),
}
