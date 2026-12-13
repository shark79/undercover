"""Have the model server force the screen into shape, where it can."""

import json
from dataclasses import replace
from typing import Any, cast

from langchain.agents.middleware import AgentMiddleware, ModelRequest, wrap_model_call
from langchain_core.messages import AIMessage, HumanMessage

from agent import models
from backend.schemas import Screen

ASK = (
    "Write the screen you are submitting, from the application and the rules above. "
    "You were about to submit this: {draft}"
)


def forced_screen() -> AgentMiddleware[Any, Any, Any]:
    """Return a middleware that has the server force each submit_screen call's screen.

    The reply's `additional_kwargs["submit_screen"]` says whether the screen was
    "forced" by the server or only "checked" against the schema by the tool.
    """

    @wrap_model_call
    def force(request, handler):
        response = handler(request)
        reply = response.result[-1]
        if not isinstance(reply, AIMessage):
            return response
        calls, route = [], None
        for call in reply.tool_calls:
            if call["name"] == "submit_screen":
                forced = ask(request, call["args"]) if models.forces_schema() else None
                route = "forced" if forced else "checked"
                calls.append({**call, "args": forced or call["args"]})
            else:
                calls.append(call)
        if route is None:
            return response
        kwargs = {**reply.additional_kwargs, "submit_screen": route}
        new = reply.model_copy(
            update={"tool_calls": calls, "additional_kwargs": kwargs}
        )
        return replace(response, result=[*response.result[:-1], new])

    return force


def ask(request: ModelRequest, draft: dict[str, Any]) -> dict[str, Any] | None:
    """Ask the same model, with no tools, for the screen; None if the server refuses."""
    structured = request.model.with_structured_output(
        Screen, method="json_schema", strict=True
    )
    messages = [
        *([request.system_message] if request.system_message else []),
        *request.messages,
        HumanMessage(ASK.format(draft=json.dumps(draft))),
    ]
    try:
        return cast(Screen, structured.invoke(messages)).model_dump()
    except Exception:  # noqa: BLE001
        return None
