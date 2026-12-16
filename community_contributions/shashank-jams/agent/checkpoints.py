"""Where the screener's threads are saved: Supabase, or memory without DATABASE_URL."""

import os
from functools import cache
from typing import Any, cast

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = "resumescreener"
POOL_SIZE = 4


@cache
def checkpointer() -> BaseCheckpointSaver:
    """Return this process's checkpointer, built the first time it is asked for.

    On Supabase: a pool of at most 4 connections, with the settings LangGraph asks
    for and our schema first. Without DATABASE_URL: memory, for this process only.
    """
    url = os.getenv("DATABASE_URL")
    if not url:
        return InMemorySaver()
    pool = ConnectionPool(
        url,
        min_size=1,
        max_size=POOL_SIZE,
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
    saver = PostgresSaver(cast(Any, pool))
    saver.setup()
    return saver
