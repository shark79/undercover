"""The one client for the ResumeScreener backend, shared by both agents."""

from typing import Any

import httpx

BACKEND_URL = "http://localhost:8100"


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
