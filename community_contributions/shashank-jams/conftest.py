import pytest
from fastapi.testclient import TestClient

from agent import checkpoints, models
from backend import agent_service
from backend.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A client on a fresh database seeded from data/."""
    monkeypatch.setenv("RESUMESCREENER_DB", str(tmp_path / "test.db"))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_screen():
    """Build a screen to submit, with every criterion at one rating."""

    def build(decision="approve", k4="pass", rating=3):
        return {
            "knockouts": {"K1": "pass", "K2": "pass", "K3": "pass", "K4": k4},
            "ratings": {
                f"C{i}": {"rating": rating, "evidence": "Built an API"}
                for i in range(1, 9)
            },
            "hold_reasons": [] if decision != "hold" else ["SQ2 is blank"],
            "decision": decision,
            "reference": ["C1", "C3"],
            "rationale": "The candidate meets the bar on C1 and C3.",
        }

    return build


@pytest.fixture
def new_run(client):
    """Start a dispatch of N at once; return its id."""

    def start(at_once=1, kind="dispatch"):
        body = {
            "kind": kind,
            "at_once": at_once,
            "set": None if kind == "dispatch" else "evaluation",
            "tiny": None if kind == "dispatch" else False,
            "model": "test-model",
            "effort": "low",
        }
        reply = client.post("/api/runs", json=body)
        assert reply.status_code == 200, reply.text
        return reply.json()["run_id"]

    return start


LIVE = (
    "DATABASE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "OPENROUTER_API_KEY",
    "MODEL_BASE_URL",
    "MODEL_API_KEY",
)


@pytest.fixture(autouse=True)
def no_live_services(monkeypatch):
    """Keep every test off Supabase, Langfuse and any model, whatever the shell has."""
    for name in LIVE:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def agent_calls(monkeypatch):
    """Record each call the backend would make to the agent's service, instead."""
    calls = []
    monkeypatch.setattr(agent_service, "send", calls.append)
    monkeypatch.setenv("RESUMESCREENER_AGENT", "http://127.0.0.1:9")
    return calls


@pytest.fixture(autouse=True)
def fresh_checkpoints():
    """Give each test its own in-memory checkpointer: tests reuse thread ids."""
    checkpoints.shared.cache_clear()


@pytest.fixture(autouse=True)
def no_models_list(monkeypatch):
    """Keep every test off OpenRouter's models list: no model forces its schema."""
    monkeypatch.setattr(models, "openrouter_models", lambda: {})
