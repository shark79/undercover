"""Trace each application's work in Langfuse, one session per application and thread."""

import os
from typing import Any

from langchain_core.runnables import RunnableConfig
from langfuse.langchain import CallbackHandler

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


def traced(application_id: str, thread_id: str, run_id: str | None) -> RunnableConfig:
    """Return the run config that traces one application's thread, or nothing.

    A run's screens share its tag, so Langfuse finds them together.
    """
    if not all(os.getenv(k) for k in KEYS):
        return RunnableConfig()
    metadata: dict[str, Any] = {
        "langfuse_session_id": f"{application_id}-{thread_id}",
        "langfuse_trace_name": f"screen {application_id}",
    }
    if run_id:
        metadata["langfuse_tags"] = [run_id]
    return RunnableConfig(callbacks=[CallbackHandler()], metadata=metadata)
