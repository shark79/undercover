import pytest
from fastapi.testclient import TestClient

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
