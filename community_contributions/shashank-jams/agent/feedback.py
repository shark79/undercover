"""Feed an agent's failed tool calls back to it, with an example of a correct call.

This is the one place a refusal from the backend becomes text for the model. The
queue agent gets it as middleware; the screener's tools node, as its wrapper.
"""

from collections.abc import Callable
from typing import Any, cast

from langchain.agents.middleware import AgentMiddleware, wrap_tool_call
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langgraph.prebuilt.tool_node import ToolCallRequest
from pydantic import BaseModel, ValidationError

from agent import api
from agent.tools import TOOL_EXAMPLES

MALFORMED = "Malformed call to"

Handler = Callable[[ToolCallRequest], Any]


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


def run_with_feedback(
    request: ToolCallRequest, handler: Handler, names: list[str]
) -> Any:
    """Run one tool call, or return how it failed, with a correct example."""
    call = request.tool_call
    name = call["name"]
    invalid = invalid_arguments(request.tool, call["args"], names)
    if invalid:
        error = f"{MALFORMED} {name}: {invalid}"
    else:
        try:
            return handler(request)
        except api.Refused as refusal:
            error = str(refusal)
    example = TOOL_EXAMPLES.get(name)
    content = f"{error}\nA correct call looks like: {example}" if example else error
    return ToolMessage(
        content=content, name=name, tool_call_id=call["id"], status="error"
    )


def repeats(state: dict[str, Any], result: Any) -> bool:
    """Say whether a failed call failed exactly as the last tool result did.

    The last result comes from the saved state, so a restart between the two
    failures still counts them.
    """
    if not isinstance(result, ToolMessage) or result.status != "error":
        return False
    last = next(
        (m for m in reversed(state["messages"]) if isinstance(m, ToolMessage)), None
    )
    return (
        last is not None
        and last.status == "error"
        and (last.name, last.text) == (result.name, result.text)
    )


def feedback(tools: list[BaseTool]) -> AgentMiddleware[Any, Any, Any]:
    """Return the queue agent's middleware: failed calls become feedback."""
    names = [t.name for t in tools]

    @wrap_tool_call
    def give_feedback(request, handler):
        return run_with_feedback(request, handler, names)

    return give_feedback


def screener_feedback(
    tools: list[BaseTool],
) -> Callable[[ToolCallRequest, Handler], Any]:
    """Return the screener's tool wrapper: feedback, and a stop on a repeat."""
    names = [t.name for t in tools]

    def give_feedback(request: ToolCallRequest, handler: Handler) -> Any:
        result = run_with_feedback(request, handler, names)
        if repeats(request.state, result):
            error = result.text.split("\n")[0]
            raise RepeatedFailure(result.name, error, result.text)
        return result

    return give_feedback
