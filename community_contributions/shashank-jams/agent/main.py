"""The queue agent: one run works the waiting applications, up to a cap."""

import json
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool

from agent import api, models
from agent.screener import screen_application
from backend.schemas import Todo

NOTHING_WAITING = "No applications are waiting"
INTERRUPTED = "The run stopped before this application was finished"


def applications() -> list[dict[str, Any]]:
    """Return the queue, in order, as the backend lists it."""
    return json.loads(api.call("GET", "/api/applications"))


def waiting() -> list[str]:
    """Return the ids of the waiting applications, oldest first."""
    return [a["application_id"] for a in applications() if a["status"] == "waiting"]


def put_back() -> None:
    """Send every application left in progress back, as a failed attempt."""
    for a in applications():
        if a["status"] == "in_progress":
            api.call(
                "POST",
                f"/api/applications/{a['application_id']}/fail",
                {"error": INTERRUPTED},
            )


def missed(cap: int, started: set[str]) -> list[str]:
    """Return the waiting applications the run should still screen within its cap.

    These are the retries, then as many new ones as the cap has room for.
    """
    ids = waiting()
    new = [i for i in ids if i not in started][: max(cap - len(started), 0)]
    return [i for i in ids if i in started] + new


def queue_tools(
    run_id: str, cap: int, started: set[str], screener_llm: BaseChatModel | None
) -> list[BaseTool]:
    """Return the queue agent's tools for one run."""

    @tool
    def list_waiting_applications() -> str:
        """List the waiting applications, oldest first, with their attempts."""
        keys = ("application_id", "submitted_on", "attempts")
        return json.dumps(
            [
                {k: a[k] for k in keys}
                for a in applications()
                if a["status"] == "waiting"
            ]
        )

    @tool
    def write_todos(todos: list[Todo]) -> str:
        """Store the run's to-do list, replacing the last one."""
        if len({t.application_id for t in todos}) > cap:
            return (
                f"Refused: the list has more applications than the run's cap of {cap}"
            )
        status = {a["application_id"]: a["status"] for a in applications()}
        wrong = [
            t.application_id
            for t in todos
            if t.state == "left_for_recruiter"
            and status.get(t.application_id) != "left_for_recruiter"
        ]
        if wrong:
            return (
                f"Refused: {', '.join(wrong)} has not failed twice, "
                "so is not left for a recruiter"
            )
        body = {"todos": [t.model_dump() for t in todos]}
        reply = api.call("PUT", f"/api/runs/{run_id}/todos", body)
        return reply if reply.startswith("Refused (") else "Saved"

    @tool("screen_application")
    def screen(application_id: str) -> str:
        """Screen one application with a fresh screener; it replies in one line."""
        status = {a["application_id"]: a["status"] for a in applications()}.get(
            application_id
        )
        if status != "waiting":
            return f"Refused: {application_id} is not waiting"
        if application_id not in started and len(started) >= cap:
            return f"Refused: this run is capped at {cap} applications"
        started.add(application_id)
        return screen_application(application_id, screener_llm)

    return [list_waiting_applications, write_todos, screen]


def finish(run_id: str, summary: str) -> None:
    """Finish the run with its summary."""
    api.call("POST", f"/api/runs/{run_id}/finish", {"summary": summary})


def work(
    run_id: str,
    cap: int,
    count: int,
    llm: BaseChatModel | None,
    screener_llm: BaseChatModel | None,
) -> str:
    """Run the queue agent and the check for missed applications; return its summary."""
    started: set[str] = set()
    instructions = json.loads(api.call("GET", "/api/instructions"))["queue"]
    agent = create_agent(
        llm or models.model(),
        tools=queue_tools(run_id, cap, started, screener_llm),
        system_prompt=instructions,
    )
    config = RunnableConfig(recursion_limit=20 + 8 * count)
    start = HumanMessage(f"Work the queue. This run's cap is {cap}.")
    state = agent.invoke({"messages": [start]}, config)
    left = missed(cap, started)
    if left:
        nudge = HumanMessage(
            f"Still waiting, within the cap of {cap}: {', '.join(left)}. Screen them."
        )
        state = agent.invoke({"messages": [*state["messages"], nudge]}, config)
    summary = state["messages"][-1].text or "The run finished with no summary."
    left = missed(cap, started)
    return f"{summary}\nNot screened: {', '.join(left)}" if left else summary


def run_queue(
    cap: int | None = None,
    llm: BaseChatModel | None = None,
    screener_llm: BaseChatModel | None = None,
) -> str:
    """Work the waiting applications in one run and return the summary.

    The queue agent uses `llm` and each screener `screener_llm`, or the default model.
    """
    put_back()
    count = len(waiting())
    if not count:
        return NOTHING_WAITING
    cap = count if cap is None else cap
    reply = api.call("POST", "/api/runs", {"cap": cap})
    if reply.startswith("Refused ("):
        raise RuntimeError(reply)
    run_id = json.loads(reply)["run_id"]
    try:
        summary = work(run_id, cap, count, llm, screener_llm)
    except (Exception, KeyboardInterrupt) as error:
        put_back()
        finish(run_id, f"The run stopped: {str(error) or type(error).__name__}")
        if isinstance(error, KeyboardInterrupt):
            raise
        return f"The run stopped: {error}"
    finish(run_id, summary)
    return summary
