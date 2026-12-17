"""Trace in Langfuse: a swarm's run as one trace, with each screen nested inside it.

A screen run outside a swarm (alone, or a resume after a sign-off) is a trace of its
own, in the session `<application id>-<thread id>`.
"""

import os
from typing import Any

from langchain_core.callbacks import BaseCallbackManager
from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import var_child_runnable_config
from langfuse.langchain import CallbackHandler

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


def keys_set() -> bool:
    """Say whether both Langfuse keys are set."""
    return all(os.getenv(k) for k in KEYS)


def screen_name(application_id: str) -> str:
    """The name of a screen's run in Langfuse, alone or nested in a swarm's trace."""
    return f"screen {application_id}"


def in_a_trace() -> bool:
    """Say whether this runs inside a graph a Langfuse handler is already tracing."""
    callbacks = (var_child_runnable_config.get() or {}).get("callbacks")
    if isinstance(callbacks, BaseCallbackManager):
        handlers: list = callbacks.handlers
    else:
        handlers = list(callbacks or [])
    return any(isinstance(h, CallbackHandler) for h in handlers)


def traced(application_id: str, thread_id: str, run_id: str | None) -> RunnableConfig:
    """Return the run config that traces one application's thread, or nothing.

    Inside a traced swarm the screen adds no handler of its own: the swarm's handler
    records it, nested under its `work` step, so no call is recorded twice. Langfuse
    keeps a session only at a trace's root, so the session applies to a screen run
    outside a swarm. A run's screens share its tag, so Langfuse finds them together.
    """
    name = screen_name(application_id)
    if not keys_set():
        return RunnableConfig(run_name=name)
    metadata: dict[str, Any] = {
        "langfuse_session_id": f"{application_id}-{thread_id}",
        "langfuse_trace_name": name,
    }
    if run_id:
        metadata["langfuse_tags"] = [run_id]
    if in_a_trace():
        return RunnableConfig(run_name=name, metadata=metadata)
    return RunnableConfig(
        run_name=name, callbacks=[CallbackHandler()], metadata=metadata
    )


def traced_run(run: dict, at_once: int) -> RunnableConfig:
    """Return the config that traces a dispatch or an evaluation as one trace.

    Its session and tag are the run's id; each screen nests inside it.
    """
    kind = "Swarm" if run["kind"] == "dispatch" else "Evaluation"
    name = f"{kind} N={at_once}"
    if not keys_set():
        return RunnableConfig(run_name=name)
    metadata = {
        "langfuse_session_id": run["run_id"],
        "langfuse_trace_name": name,
        "langfuse_tags": [run["run_id"], run["kind"]],
    }
    return RunnableConfig(
        run_name=name, callbacks=[CallbackHandler()], metadata=metadata
    )
