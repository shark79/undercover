"""The screener as a LangGraph graph: its state, nodes and edges.

The graph saves its state after every step, so an application stopped partway
carries on from its last step, and a rejection that needs a sign-off waits for one
at `interrupt()`. Where it goes after a screen is the backend's call, read from the
application's status; the graph applies no rule of its own.
"""

import json
from typing import Annotated, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt

from agent import api, checkpoints, models, tools
from agent.feedback import RepeatedFailure, screener_feedback
from agent.forced import force_screen

RESULT_LIMIT = 500


class ScreenState(TypedDict):
    """What the graph keeps for one application's thread."""

    messages: Annotated[list[AnyMessage], add_messages]
    application_id: str


def label(tool_name: str, route: str | None) -> str:
    """Name a tool call, saying whether a submitted screen was forced or checked."""
    return (
        f"{tool_name} ({route})"
        if tool_name == "submit_screen" and route
        else tool_name
    )


def steps(message: BaseMessage) -> list[dict[str, str]]:
    """Turn one message into the steps the dashboard shows."""
    if isinstance(message, ToolMessage):
        return [{"kind": "tool_result", "detail": message.text[:RESULT_LIMIT]}]
    if isinstance(message, AIMessage) and message.tool_calls:
        route = message.additional_kwargs.get("submit_screen")
        return [
            {
                "kind": "tool_call",
                "detail": f"{label(c['name'], route)} {json.dumps(c['args'])}",
            }
            for c in message.tool_calls
        ]
    return [{"kind": "reply", "detail": message.text}]


def record(application_id: str, message: BaseMessage) -> None:
    """Record a message's steps on the application."""
    for step in steps(message):
        api.record_step(application_id, step)


def release(application_id: str) -> dict:
    """Release the decision; the backend refuses it until it is final."""
    return api.release_decision(application_id)


def screen_accepted(state: ScreenState) -> bool:
    """Say whether a submit_screen in the last tools step succeeded."""
    for message in reversed(state["messages"]):
        if not isinstance(message, ToolMessage):
            return False
        if message.name == "submit_screen" and message.status != "error":
            return True
    return False


def tools_node() -> ToolNode:
    """Run the screener's tool calls, with feedback, recording each result."""
    feedback = screener_feedback(tools.SCREENER_TOOLS)

    def run_tool(request, handler):
        application_id = request.state["application_id"]
        try:
            result = feedback(request, handler)
        except RepeatedFailure as failure:
            step = {"kind": "tool_result", "detail": failure.feedback[:RESULT_LIMIT]}
            api.record_step(application_id, step)
            raise
        if isinstance(result, ToolMessage):
            record(application_id, result)
        return result

    return ToolNode(tools.SCREENER_TOOLS, wrap_tool_call=run_tool)


Screener = CompiledStateGraph[
    ScreenState, tools.ScreenerContext, ScreenState, ScreenState
]


def build(llm: BaseChatModel | None, instructions: str) -> Screener:
    """Build the screener's graph on the checkpointer, with its instructions."""
    system = SystemMessage(instructions)

    def agent(state: ScreenState):
        """Call the model with the conversation so far; force the screen if it can."""
        model = llm or models.model()
        messages = state["messages"]
        reply = model.bind_tools(tools.SCREENER_TOOLS).invoke([system, *messages])
        reply = force_screen(model, system, messages, reply)
        record(state["application_id"], reply)
        return {"messages": [reply]}

    def after_agent(state: ScreenState):
        """Run the tools the model asked for, or end when it asks for none."""
        last = state["messages"][-1]
        return "tools" if isinstance(last, AIMessage) and last.tool_calls else END

    def after_tools(state: ScreenState):
        """Back to the model, or on to the backend's word once a screen is accepted."""
        return "route" if screen_accepted(state) else "agent"

    def route(state: ScreenState) -> Command:
        """Go where the backend's status sends a screened application.

        A node, not an edge, so a failed read is rerun from the saved step.
        """
        status = api.get_application(state["application_id"])["status"]
        if status == "waiting_for_sign_off":
            return Command(goto="sign_off")
        return Command(goto="release" if status == "in_progress" else END)

    def sign_off(state: ScreenState):
        """Wait for a recruiter's sign-off, unless it is already saved."""
        if not api.get_application(state["application_id"])["sign_off"]:
            interrupt({"application_id": state["application_id"]})
        return {}

    def release_decision(state: ScreenState):
        """Release the screened decision."""
        release(state["application_id"])
        return {}

    builder = StateGraph(ScreenState, context_schema=tools.ScreenerContext)
    builder.add_node("agent", agent)
    builder.add_node("tools", tools_node())
    builder.add_node("route", route, destinations=("sign_off", "release", END))
    builder.add_node("sign_off", sign_off)
    builder.add_node("release", release_decision)
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", after_agent, ["tools", END])
    builder.add_conditional_edges("tools", after_tools, ["agent", "route"])
    builder.add_edge("sign_off", "release")
    builder.add_edge("release", END)
    return builder.compile(checkpointer=checkpoints.checkpointer())
