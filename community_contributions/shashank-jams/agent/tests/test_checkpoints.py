import threading
from typing import cast

import pytest

from agent import checkpoints


class FakePool:
    def __init__(self, url, **settings):
        self.url, self.settings, self.sql = url, settings, []

    def connection(self):
        pool = self

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, sql):
                pool.sql.append(sql)

        return Connection()


class FakeSaver:
    made: list["FakeSaver"] = []

    def __init__(self, pool):
        self.pool, self.set_up = pool, False
        self.made.append(self)

    def setup(self):
        self.set_up = True


@pytest.fixture
def supabase(monkeypatch):
    FakeSaver.made = []
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@pooler.example/postgres")
    monkeypatch.setattr(checkpoints, "ConnectionPool", FakePool)
    monkeypatch.setattr(checkpoints, "PostgresSaver", FakeSaver)


def in_another_thread(call):
    held = []
    thread = threading.Thread(target=lambda: held.append(call()))
    thread.start()
    thread.join()
    return held[0]


def test_without_database_url_every_thread_shares_one_memory_saver():
    saver = checkpoints.checkpointer()
    assert type(saver).__name__ == "InMemorySaver"
    assert in_another_thread(checkpoints.checkpointer) is saver


def test_on_supabase_the_pool_has_four_connections_a_300_second_wait_and_our_schema(
    supabase,
):
    checkpoints.checkpointer()
    pool = cast(FakePool, checkpoints.shared())
    settings = pool.settings
    assert (settings["min_size"], settings["max_size"]) == (1, 4)
    assert settings["timeout"] == 300
    assert settings["kwargs"]["autocommit"] is True
    assert settings["kwargs"]["prepare_threshold"] == 0
    assert settings["kwargs"]["options"] == "-c search_path=resumescreener"
    assert pool.sql == ["CREATE SCHEMA IF NOT EXISTS resumescreener"]
    assert FakeSaver.made[0].set_up


def test_on_supabase_two_threads_get_two_savers_on_one_pool(supabase):
    mine = checkpoints.checkpointer()
    assert checkpoints.checkpointer() is mine
    theirs = in_another_thread(checkpoints.checkpointer)
    assert theirs is not mine
    assert cast(FakeSaver, theirs).pool is cast(FakeSaver, mine).pool
    assert FakeSaver.made[0].set_up
    assert len({id(s.pool) for s in FakeSaver.made}) == 1
