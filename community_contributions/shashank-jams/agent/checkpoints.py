"""Where the screener's threads are saved: Supabase, or memory without DATABASE_URL."""

import os
import threading
from functools import cache
from typing import Any, cast

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = "resumescreener"
POOL_SIZE = 4
# A screen waits for a free connection rather than fail: 300 s, not psycopg's 30.
POOL_TIMEOUT = 300

_mine = threading.local()


@cache
def shared() -> ConnectionPool[Any] | InMemorySaver:
    """Return this process's pool, or its one memory saver, built the first time.

    On Supabase: a pool of at most 4 connections, with the settings LangGraph asks
    for and our schema first, and the tables set up once. Without DATABASE_URL:
    memory, for this process only, shared by every thread.
    """
    url = os.getenv("DATABASE_URL")
    if not url:
        return InMemorySaver()
    pool = ConnectionPool(
        url,
        min_size=1,
        max_size=POOL_SIZE,
        timeout=POOL_TIMEOUT,
        open=True,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={SCHEMA}",
        },
    )
    with pool.connection() as conn:
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    PostgresSaver(cast(Any, pool)).setup()
    return pool


def checkpointer() -> BaseCheckpointSaver:
    """Return this thread's checkpointer.

    PostgresSaver holds a lock around every database call, so each thread gets a
    saver of its own on the shared pool: 25 screens at once don't take turns.
    """
    base = shared()
    if isinstance(base, InMemorySaver):
        return base
    held = getattr(_mine, "saver", None)
    if held is None or held[0] is not base:
        held = _mine.saver = (base, PostgresSaver(cast(Any, base)))
    return held[1]
