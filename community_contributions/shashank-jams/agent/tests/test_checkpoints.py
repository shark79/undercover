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
    def __init__(self, pool):
        self.pool, self.set_up = pool, False

    def setup(self):
        self.set_up = True


def test_without_database_url_the_checkpoints_stay_in_memory():
    assert type(checkpoints.checkpointer()).__name__ == "InMemorySaver"


def test_on_supabase_the_checkpointer_uses_four_connections_and_our_schema(
    monkeypatch,
):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@pooler.example/postgres")
    monkeypatch.setattr(checkpoints, "ConnectionPool", FakePool)
    monkeypatch.setattr(checkpoints, "PostgresSaver", FakeSaver)
    saver = checkpoints.checkpointer()
    assert isinstance(saver, FakeSaver)
    settings = saver.pool.settings
    assert (settings["min_size"], settings["max_size"]) == (1, 4)
    assert settings["kwargs"]["autocommit"] is True
    assert settings["kwargs"]["prepare_threshold"] == 0
    assert settings["kwargs"]["options"] == "-c search_path=resumescreener"
    assert saver.pool.sql == ["CREATE SCHEMA IF NOT EXISTS resumescreener"]
    assert saver.set_up
    checkpoints.checkpointer.cache_clear()
