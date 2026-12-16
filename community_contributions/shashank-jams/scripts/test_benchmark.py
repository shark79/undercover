import os

from langchain_core.messages import AIMessage

from agent import api
from agent.tests.stubs import FailingModel, StubModel, counting
from scripts.benchmark import benchmark, slug, tool_counts

EXPECTED = {
    "application_id": "APP-5001",
    "difficulty": "routine",
    "decision": "approve",
    "knockouts": {"K1": "pass", "K2": "pass", "K3": "pass", "K4": "pass"},
    "critical": {"C1": 3, "C3": 3},
    "score_band": "60-79",
    "tiny": True,
}


def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("RESUMESCREENER_DB", str(tmp_path / "unused.db"))
    monkeypatch.setattr(api, "backend", api.backend)


def test_a_right_screen_is_scored(monkeypatch, tmp_path, make_screen):
    isolate(monkeypatch, tmp_path)
    replies = [
        counting(),
        AIMessage(
            content="",
            tool_calls=[{"name": "submit_screen", "args": make_screen(), "id": "1"}],
        ),
        AIMessage(content="Approved."),
    ]
    rows = benchmark(tmp_path / "run.db", [EXPECTED], StubModel(messages=iter(replies)))
    assert rows[0]["decision"] == "approve"
    assert rows[0]["score"] == 60.0
    assert rows[0]["right"] is True
    assert rows[0]["error"] == ""


def test_a_failed_run_counts_as_no_screen(monkeypatch, tmp_path):
    isolate(monkeypatch, tmp_path)
    rows = benchmark(tmp_path / "run.db", [EXPECTED], FailingModel(messages=iter([])))
    assert rows[0]["decision"] == "no screen"
    assert rows[0]["right"] is False
    assert "The model timed out" in rows[0]["error"]


def test_a_malformed_call_is_counted_in_the_row(monkeypatch, tmp_path, make_screen):
    isolate(monkeypatch, tmp_path)
    replies = [
        counting(),
        AIMessage(
            content="",
            tool_calls=[
                {"name": "calculate_score", "args": {"ratings": {}}, "id": "1"}
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[{"name": "submit_screen", "args": make_screen(), "id": "2"}],
        ),
        AIMessage(content="Approved."),
    ]
    rows = benchmark(tmp_path / "run.db", [EXPECTED], StubModel(messages=iter(replies)))
    assert rows[0]["tool_calls"] == 3
    assert rows[0]["tool_errors"] == 1
    assert rows[0]["decision"] == "approve"
    assert "input_tokens" in rows[0]


def test_slug():
    assert slug("qwen3.5:4b, Ollama") == "qwen3-5-4b-ollama"


def test_tool_counts():
    steps = [
        {"kind": "start", "detail": "Started"},
        {"kind": "tool_call", "detail": "submit_screen {}"},
        {
            "kind": "tool_result",
            "detail": "Malformed call to submit_screen: knockouts: Field required",
        },
        {"kind": "tool_call", "detail": "submit_screen {}"},
        {
            "kind": "tool_result",
            "detail": "Refused (422): An unclear knock-out is a hold",
        },
        {"kind": "tool_call", "detail": "get_rubric {}"},
        {"kind": "tool_result", "detail": '{"text": "# Rubric"}'},
    ]
    assert tool_counts(steps) == {"tool_calls": 3, "tool_errors": 1, "refusals": 1}


def test_the_benchmark_keeps_its_own_sqlite_database_with_database_url_set(
    monkeypatch, tmp_path
):
    isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@supabase.example/postgres")
    database = tmp_path / "run.db"
    benchmark(database, [], StubModel(messages=iter([])))
    assert "DATABASE_URL" not in os.environ
    assert os.environ["RESUMESCREENER_DB"] == str(database)
    assert database.exists()
