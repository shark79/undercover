"""Feed an agent's failed tool calls back to it, with an example of a correct call.

This is the one place a refusal from the backend becomes text for the model.
"""

from typing import Any, cast

from langchain.agents.middleware import AgentMiddleware, wrap_tool_call
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ValidationError

from agent import api
from agent.tools import TOOL_EXAMPLES

MALFORMED = "Malformed call to"


class RepeatedFailure(Exception):
    """The same tool call failed the same way twice in a row."""

    def __init__(self, tool: str, error: str, feedback: str) -> None:
        super().__init__(f"{tool} failed twice in a row with the same error: {error}")
        self.feedback = feedback


def invalid_arguments(
    tool: BaseTool | None, args: dict[str, object], names: list[str]
) -> str | None:
    """Return what is wrong with a call's arguments, or None if they fit."""
    if tool is None:
        return f"there is no such tool; the tools are {', '.join(names)}"
    try:
        cast(type[BaseModel], tool.tool_call_schema).model_validate(args)
    except ValidationError as error:
        return "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
        )
    return None


def feedback(
    tools: list[BaseTool], stop_on_repeat: bool
) -> AgentMiddleware[Any, Any, Any]:
    """Return a middleware for one agent that turns failed calls into feedback.

    With `stop_on_repeat`, the same failure twice in a row raises RepeatedFailure.
    """
    last: tuple[str, str] | None = None
    names = [t.name for t in tools]

    @wrap_tool_call
    def give_feedback(request, handler):
        nonlocal last
        call = request.tool_call
        name = call["name"]
        invalid = invalid_arguments(request.tool, call["args"], names)
        if invalid:
            error = f"{MALFORMED} {name}: {invalid}"
        else:
            try:
                result = handler(request)
            except api.Refused as refusal:
                error = str(refusal)
            else:
                last = None
                return result
        example = TOOL_EXAMPLES.get(name)
        content = f"{error}\nA correct call looks like: {example}" if example else error
        if stop_on_repeat and last == (name, error):
            raise RepeatedFailure(name, error, content)
        last = (name, error)
        return ToolMessage(
            content=content, name=name, tool_call_id=call["id"], status="error"
        )

    return give_feedback
