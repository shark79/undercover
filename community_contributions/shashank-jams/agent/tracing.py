"""Trace each application's work in Langfuse, one session per application and thread."""

import os

from langchain_core.runnables import RunnableConfig
from langfuse.langchain import CallbackHandler

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


def traced(application_id: str, thread_id: str) -> RunnableConfig:
    """Return the run config that traces one application's thread, or nothing."""
    if not all(os.getenv(k) for k in KEYS):
        return RunnableConfig()
    return RunnableConfig(
        callbacks=[CallbackHandler()],
        metadata={
            "langfuse_session_id": f"{application_id}-{thread_id}",
            "langfuse_trace_name": f"screen {application_id}",
        },
    )
