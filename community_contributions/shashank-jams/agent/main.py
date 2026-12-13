"""The queue agent harness: one run works the waiting applications, up to a cap."""

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from agent import api, models, tools
from agent.feedback import feedback
from agent.screener import screen_application

NOTHING_WAITING = "No applications are waiting"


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
        middleware=[feedback(tools.QUEUE_TOOLS, stop_on_repeat=False)],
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


def run_queue(
    cap: int | None = None,
    llm: BaseChatModel | None = None,
    screener_llm: BaseChatModel | None = None,
) -> str:
    """Work the waiting applications in one run and return the summary.

    The queue agent uses `llm` and each screener `screener_llm`, or the default model.
    """
    count = len(api.waiting_applications())
    if not count:
        return NOTHING_WAITING
    cap = count if cap is None else cap
    run_id = api.start_run(cap)["run_id"]
    try:
        summary = work_queue(run_id, cap, count, llm, screener_llm)
    except (Exception, KeyboardInterrupt) as error:
        stopped = f"The run stopped: {str(error) or type(error).__name__}"
        api.finish_run(run_id, stopped)
        if isinstance(error, KeyboardInterrupt):
            raise
        return stopped
    api.finish_run(run_id, summary)
    return summary
