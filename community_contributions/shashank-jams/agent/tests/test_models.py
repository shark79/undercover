import httpx
import pytest
from pydantic import SecretStr

from agent import models
from agent.models import openrouter_models as real_listing


def key(llm):
    assert isinstance(llm.openai_api_key, SecretStr)
    return llm.openai_api_key.get_secret_value()


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-openrouter-key")
    for name in ("MODEL_NAME", "MODEL_BASE_URL", "MODEL_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_the_default_model_is_luna_at_low_effort():
    llm = models.model()
    assert llm.model_name == "openai/gpt-6-luna"
    assert llm.reasoning_effort == "low"
    assert llm.request_timeout == 120
    assert llm.max_retries == 3
    assert llm.openai_api_base == "https://openrouter.ai/api/v1"


def test_model_name_replaces_the_default_and_the_effort(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    llm = models.model()
    assert llm.model_name == "openrouter/free"
    assert llm.reasoning_effort is None


def test_the_openrouter_key_goes_only_to_openrouter(monkeypatch):
    assert key(models.model()) == "secret-openrouter-key"
    monkeypatch.setenv("MODEL_NAME", "qwen3.5:9b")
    monkeypatch.setenv("MODEL_BASE_URL", "http://localhost:11434/v1")
    llm = models.model()
    assert llm.openai_api_base == "http://localhost:11434/v1"
    assert key(llm) == "none"
    monkeypatch.setenv("MODEL_API_KEY", "server-key")
    assert key(models.model()) == "server-key"


def test_a_server_at_model_base_url_forces_the_schema(monkeypatch):
    monkeypatch.setenv("MODEL_BASE_URL", "http://localhost:8000/v1")
    assert models.forces_schema() is True


def test_an_openrouter_model_forces_the_schema_when_it_lists_structured_outputs(
    monkeypatch,
):
    listed = {
        models.DEFAULT_MODEL: ["tools", "structured_outputs"],
        "other/model": ["tools"],
    }
    monkeypatch.setattr(models, "openrouter_models", lambda: listed)
    assert models.forces_schema() is True
    monkeypatch.setenv("MODEL_NAME", "other/model")
    assert models.forces_schema() is False
    monkeypatch.setenv("MODEL_NAME", "not/listed")
    assert models.forces_schema() is False


def test_the_models_list_is_fetched_once_without_a_key(monkeypatch):
    seen = []

    def get(url, **kwargs):
        seen.append((url, kwargs))
        body = {"data": [{"id": "a/b", "supported_parameters": ["structured_outputs"]}]}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    real_listing.cache_clear()
    assert real_listing() == {"a/b": ["structured_outputs"]}
    assert real_listing() == {"a/b": ["structured_outputs"]}
    assert len(seen) == 1
    assert seen[0][0] == "https://openrouter.ai/api/v1/models"
    assert "headers" not in seen[0][1]
    real_listing.cache_clear()


def test_a_models_list_that_cannot_be_fetched_does_not_force_the_schema(monkeypatch):
    def down():
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(models, "openrouter_models", down)
    assert models.forces_schema() is False


def test_model_name_is_the_one_default(monkeypatch):
    assert models.model_name() == models.DEFAULT_MODEL
    monkeypatch.setenv("MODEL_NAME", "other/model")
    assert models.model_name() == "other/model"


def test_a_run_records_low_effort_or_none_with_model_name(monkeypatch):
    assert models.effort() == "low"
    monkeypatch.setenv("MODEL_NAME", "other/model")
    assert models.effort() == "none"
