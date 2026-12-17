"""Have the model server force the screen into shape, where it can."""

import json
from typing import Any, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from agent import models
from backend.schemas import Screen

ASK = (
    "Write the screen you are submitting, from the application and the rules above. "
    "You were about to submit this: {draft}"
)


def force_screen(
    model: BaseChatModel,
    system: SystemMessage,
    messages: list[AnyMessage],
    reply: AIMessage,
    config: RunnableConfig | None = None,
) -> AIMessage:
    """Have the server force each submit_screen call's screen, where it can.

    The reply's `additional_kwargs["submit_screen"]` says whether the screen was
    "forced" by the server or only "checked" against the schema by the tool.
    """
    calls, route = [], None
    for call in reply.tool_calls:
        if call["name"] == "submit_screen":
            forced = (
                ask(model, system, messages, call["args"], config)
                if models.forces_schema()
                else None
            )
            route = "forced" if forced else "checked"
            calls.append({**call, "args": forced or call["args"]})
        else:
            calls.append(call)
    if route is None:
        return reply
    kwargs = {**reply.additional_kwargs, "submit_screen": route}
    return reply.model_copy(update={"tool_calls": calls, "additional_kwargs": kwargs})


def ask(
    model: BaseChatModel,
    system: SystemMessage,
    messages: list[AnyMessage],
    draft: dict[str, Any],
    config: RunnableConfig | None = None,
) -> dict[str, Any] | None:
    """Ask the same model, with no tools, for the screen; None if the server refuses."""
    structured = model.with_structured_output(Screen, method="json_schema", strict=True)
    prompt = [system, *messages, HumanMessage(ASK.format(draft=json.dumps(draft)))]
    try:
        return cast(Screen, structured.invoke(prompt, config)).model_dump()
    except Exception:  # noqa: BLE001
        return None
