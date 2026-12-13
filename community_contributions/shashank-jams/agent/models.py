"""The model the agents run on."""

import os
from functools import cache

import httpx
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
DEFAULT_EFFORT = "medium"
MODEL_TIMEOUT_SECONDS = 120
MODEL_RETRIES = 5


def model_name() -> str:
    """Return the model in MODEL_NAME, or the default."""
    return os.getenv("MODEL_NAME") or DEFAULT_MODEL


def model() -> ChatOpenAI:
    """Return the model in MODEL_NAME, or GPT-6 Luna at medium reasoning effort.

    MODEL_BASE_URL points at any OpenAI-compatible server, such as Ollama or vLLM.
    """
    base_url = os.getenv("MODEL_BASE_URL")
    # The OpenRouter key only ever goes to OpenRouter.
    key = (os.getenv("MODEL_API_KEY") or "none") if base_url else None
    return ChatOpenAI(
        model=model_name(),
        base_url=base_url or OPENROUTER_BASE_URL,
        api_key=SecretStr(key or os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if os.getenv("MODEL_NAME") else DEFAULT_EFFORT,
        timeout=MODEL_TIMEOUT_SECONDS,
        max_retries=MODEL_RETRIES,
    )


@cache
def openrouter_models() -> dict[str, list[str]]:
    """Return each OpenRouter model's supported parameters, from its public list."""
    reply = httpx.get(f"{OPENROUTER_BASE_URL}/models", timeout=30)
    reply.raise_for_status()
    return {m["id"]: m["supported_parameters"] for m in reply.json()["data"]}


def forces_schema() -> bool:
    """Say whether the model's server can force a reply to match a JSON schema."""
    if os.getenv("MODEL_BASE_URL"):
        return True
    try:
        listed = openrouter_models().get(model_name(), [])
    except httpx.HTTPError:
        return False
    return "structured_outputs" in listed
