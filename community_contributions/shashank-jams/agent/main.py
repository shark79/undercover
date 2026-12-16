"""The queue agent harness: one run works the waiting applications, up to a cap."""

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from agent import api, models, tools
from agent.feedback import feedback
from agent.screener import carry_on, screen_application

NOTHING_WAITING = "No applications are waiting"
STOPPED = (
    "The run stopped before it finished; the next run carried on its applications."
)


def work_queue(
    run_id: str,
    cap: int,
    count: int,
    llm: BaseChatModel | None,
    screener_llm: BaseChatModel | None,
) -> str:
    """Run the queue agent and the check for missed applications; return its summary."""
    agent = create_agent(
        llm or models.model(),
        tools=tools.QUEUE_TOOLS,
        system_prompt=api.get_instructions()["queue"],
        middleware=[feedback(tools.QUEUE_TOOLS)],
        context_schema=tools.QueueContext,
    )
    context = tools.QueueContext(
        run_id, lambda a: screen_application(a, run_id, screener_llm)
    )
    config = RunnableConfig(recursion_limit=20 + 8 * count)
    start = HumanMessage(f"Work the queue. This run's cap is {cap}.")
    state = agent.invoke({"messages": [start]}, config, context=context)
    left = api.get_run(run_id)["to_screen"]
    if left:
        nudge = HumanMessage(
            f"Still waiting, within the cap of {cap}: {', '.join(left)}. Screen them."
        )
        state = agent.invoke(
            {"messages": [*state["messages"], nudge]}, config, context=context
        )
        left = api.get_run(run_id)["to_screen"]
    summary = state["messages"][-1].text or "The run finished with no summary."
    return f"{summary}\nNot screened: {', '.join(left)}" if left else summary


def carry_on_stopped(llm: BaseChatModel | None) -> list[str]:
    """Carry on what was left in progress, then finish the run that stopped.

    That is the stopped run's own applications, and any screened application not
    yet released, which needs only its release. An application screened alone in
    another terminal, with no screen yet, is left to it.
    """
    latest = api.get_latest_run()
    stopped = latest["run_id"] if latest and not latest["finished_at"] else None
    lines = [
        carry_on(a["application_id"], llm)
        for a in api.list_applications()
        if a["status"] == "in_progress"
        and ((stopped and a["run_id"] == stopped) or a["decision"] is not None)
    ]
    if stopped:
        api.finish_run(stopped, STOPPED)
    return lines


def run_queue(
    cap: int | None = None,
    llm: BaseChatModel | None = None,
    screener_llm: BaseChatModel | None = None,
) -> str:
    """Carry on a stopped run, then work the waiting applications; return the summary.

    The queue agent uses `llm` and each screener `screener_llm`, or the default model.
    A stop (Ctrl-C, a kill) leaves the run unfinished, for the next run to finish.
    """
    carried = carry_on_stopped(screener_llm)
    count = len(api.waiting_applications())
    if not count:
        return "\n".join([*carried, NOTHING_WAITING])
    cap = count if cap is None else cap
    run_id = api.start_run(cap)["run_id"]
    try:
        summary = work_queue(run_id, cap, count, llm, screener_llm)
    except Exception as error:  # noqa: BLE001
        summary = f"The run stopped: {str(error) or type(error).__name__}"
    api.finish_run(run_id, summary)
    return "\n".join([*carried, summary])
