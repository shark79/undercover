"""Feed a screener's failed tool calls back to it, with an example of a correct call."""

from typing import cast

from langchain.agents.middleware import AgentMiddleware, wrap_tool_call
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ValidationError

RATING = '{"rating": 3, "evidence": "the resume line it rests on"}'
EXAMPLES = {
    "get_screening_input": "get_screening_input()",
    "get_candidate_history": "get_candidate_history()",
    "read_sections": 'read_sections(ids=["rubric-3", "job-description-3"])',
    "calculate_score": f"calculate_score(ratings={{C1: {RATING}, C2: ..., C8: ...}}), "
    "all eight ratings, each with its evidence",
    "submit_screen": (
        'submit_screen(knockouts={"K1": "pass", "K2": "pass", "K3": "pass", '
        '"K4": "pass"}, ratings={C1: ..., C8: ...} as in calculate_score, '
        'hold_reasons=[], decision="approve", reference=["C1", "C3"], '
        'rationale="Two or three sentences citing ids.")'
    ),
    "release_decision": "release_decision()",
}


class RepeatedFailure(Exception):
    """The same tool call failed the same way twice in a row."""

    def __init__(self, tool: str, error: str, feedback: str) -> None:
        super().__init__(f"{tool} failed twice in a row with the same error: {error}")
        self.feedback = feedback


def invalid_arguments(tool: BaseTool | None, args: dict[str, object]) -> str | None:
    """Return what is wrong with a call's arguments, or None if they fit."""
    if tool is None:
        return f"there is no such tool; the tools are {', '.join(EXAMPLES)}"
    try:
        cast(type[BaseModel], tool.args_schema).model_validate(args)
    except ValidationError as error:
        return "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
        )
    return None


def feedback() -> AgentMiddleware:
    """Return a middleware for one screener that turns failed calls into feedback."""
    last: tuple[str, str] | None = None

    @wrap_tool_call
    def give_feedback(request, handler):
        nonlocal last
        call = request.tool_call
        name = call["name"]
        error = invalid_arguments(request.tool, call["args"])
        result = None if error else handler(request)
        if result is not None:
            text = result.text if isinstance(result, ToolMessage) else ""
            if not text.startswith("Refused ("):
                last = None
                return result
            error = text
        else:
            error = f"Malformed call to {name}: {error}"
        content = f"{error}\nA correct call looks like: {EXAMPLES.get(name, '')}"
        if last == (name, error):
            raise RepeatedFailure(name, error, content)
        last = (name, error)
        return ToolMessage(
            content=content, name=name, tool_call_id=call["id"], status="error"
        )

    return give_feedback
