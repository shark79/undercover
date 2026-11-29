import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A client on a fresh database seeded from data/."""
    monkeypatch.setenv("RESUMESCREENER_DB", str(tmp_path / "test.db"))
    with TestClient(app) as test_client:
        yield test_client
