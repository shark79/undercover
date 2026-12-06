"""The ResumeScreener Agent."""

import json
import os
from typing import Any

import httpx
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from backend.schemas import RatingValues, Screen

load_dotenv(override=True)

BACKEND_URL = "http://localhost:8100"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
RESULT_LIMIT = 500
MODEL_TIMEOUT_SECONDS = 120
NO_SCREEN = "The agent finished without submitting a screen."


def backend() -> httpx.Client:
    """Return a client for the ResumeScreener backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def call(method: str, path: str, body: Any = None) -> str:
    """Call the backend and return its reply as text, refusals included."""
    with backend() as client:
        response = client.request(method, path, json=body)
    if response.is_success:
        return response.text
    return f"Refused ({response.status_code}): {response.json()['detail']}"


def tools_for(application_id: str) -> list[BaseTool]:
    """Return the agent's tools, each bound to the one application it screens."""
    base = f"/api/applications/{application_id}"

    @tool
    def get_screening_input() -> str:
        """Read the application: resume, screening answers, questions, cover letter."""
        return call("GET", f"{base}/screening-input")

    @tool
    def get_candidate_history() -> str:
        """Read the candidate's earlier applications to Company XYZ."""
        return call("GET", f"{base}/history")

    @tool
    def get_job_description() -> str:
        """Read the job description, with the requirement ids to cite."""
        return call("GET", "/api/job-description")

    @tool
    def get_rubric() -> str:
        """Read the screening rubric: knock-outs, criteria, holds and the record."""
        return call("GET", "/api/rubric")

    @tool
    def calculate_score(ratings: RatingValues) -> str:
        """Work out the score from the eight ratings, 0 to 5 each."""
        return call("POST", "/api/score", ratings.model_dump())

    @tool(args_schema=Screen)
    def submit_screen(**screen: Any) -> str:
        """Submit the screen. The backend adds the score and any sign-off needed."""
        return call("POST", f"{base}/screen", Screen(**screen).model_dump())

    @tool
    def release_decision() -> str:
        """Release an approve or reject to the candidate, once it is final."""
        return call("POST", f"{base}/release")

    return [
        get_screening_input,
        get_candidate_history,
        get_job_description,
        get_rubric,
        calculate_score,
        submit_screen,
        release_decision,
    ]


def model() -> ChatOpenAI:
    """Return the model in MODEL_NAME, or GPT-6 Luna, on OpenRouter or MODEL_BASE_URL.

    MODEL_BASE_URL points at any OpenAI-compatible server, such as Ollama or vLLM.
    """
    name = os.getenv("MODEL_NAME")
    base_url = os.getenv("MODEL_BASE_URL")
    # The OpenRouter key only ever goes to OpenRouter.
    key = (os.getenv("MODEL_API_KEY") or "none") if base_url else None
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=base_url or OPENROUTER_BASE_URL,
        api_key=SecretStr(key or os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        timeout=MODEL_TIMEOUT_SECONDS,
        max_retries=1,
    )


def steps(message: BaseMessage) -> list[dict[str, str]]:
    """Turn one message from the agent into the steps the dashboard shows."""
    if isinstance(message, ToolMessage):
        return [{"kind": "tool_result", "detail": message.text[:RESULT_LIMIT]}]
    if isinstance(message, AIMessage) and message.tool_calls:
        return [
            {"kind": "tool_call", "detail": f"{c['name']} {json.dumps(c['args'])}"}
            for c in message.tool_calls
        ]
    return [{"kind": "reply", "detail": message.text}]


def screen(agent: Any, application_id: str, thread_id: str) -> str:
    """Stream the agent on one application, recording each step; return its reply."""
    reply = ""
    updates = agent.stream(
        {"messages": [{"role": "user", "content": f"Screen {application_id}."}]},
        config={"configurable": {"thread_id": thread_id}},
        stream_mode="updates",
    )
    messages = (m for update in updates for n in update.values() for m in n["messages"])
    for message in messages:
        for step in steps(message):
            call("POST", f"/api/applications/{application_id}/steps", step)
            if step["kind"] == "reply":
                reply = step["detail"]
    return reply


def run(application_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Screen one application and return the agent's final reply."""
    base = f"/api/applications/{application_id}"
    with backend() as client:
        client.post(f"{base}/start", json={"thread_id": thread_id}).raise_for_status()
        instructions = client.get("/api/instructions").json()["text"]
    agent = create_agent(
        llm or model(), tools=tools_for(application_id), system_prompt=instructions
    )
    try:
        reply = screen(agent, application_id, thread_id)
    except Exception as error:
        call("POST", f"{base}/abandon", {"error": f"The run failed: {error}"})
        raise
    with backend() as client:
        status = client.get(base).json()["status"]
    if status == "in_progress":
        call("POST", f"{base}/abandon", {"error": NO_SCREEN})
    return reply
