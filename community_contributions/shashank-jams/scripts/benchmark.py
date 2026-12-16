"""Run the ResumeScreener Agent over the queue with one model and record how it did.

The model comes from MODEL_NAME and MODEL_BASE_URL, exactly as for the agent. Each run
gets its own fresh database and an in-process backend, so it never touches
backend/resumescreener.db or a running dev server. Results go to labs/results/.

    MODEL_BASE_URL=http://localhost:11434/v1 MODEL_NAME=qwen3.5:4b \\
        uv run -m scripts.benchmark --label "qwen3.5:4b, Ollama" --where "This Mac"

For a rented GPU, add --hourly-cost (USD an hour) and --startup-seconds (the time the
pod spent starting and loading the model, which is billed too).
"""

import argparse
import json
import os
import re
import time
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi.testclient import TestClient
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.language_models import BaseChatModel

from agent import api, models
from agent.feedback import MALFORMED
from agent.screener import screen_application
from backend import db
from backend.main import app
from scripts.evaluate import KEY, check

RESULTS = Path(__file__).resolve().parent.parent / "labs" / "results"


def slug(label: str) -> str:
    """Turn a label into a file name."""
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def tool_counts(steps: list[dict[str, Any]]) -> dict[str, int]:
    """Count the agent's tool calls, and the ones that failed and why.

    A tool error is a call whose arguments didn't fit the tool's schema, so the tool
    never ran (the model mangled the call); the screener's feedback marks it "Malformed
    call to". A refusal is a well-formed call the backend turned down under the rubric's
    rules.
    """
    results = [s["detail"] for s in steps if s["kind"] == "tool_result"]
    return {
        "tool_calls": sum(s["kind"] == "tool_call" for s in steps),
        "tool_errors": sum(r.startswith(MALFORMED) for r in results),
        "refusals": sum(r.startswith(f"{api.REFUSAL} (") for r in results),
    }


def screen_one(expected: dict[str, Any], llm: BaseChatModel | None) -> dict[str, Any]:
    """Screen one application with the agent, and score it against the answer key."""
    application_id = expected["application_id"]
    start = time.perf_counter()
    with get_usage_metadata_callback() as usage:
        screen_application(application_id, None, llm)
    seconds = round(time.perf_counter() - start, 1)
    screen = api.get_application(application_id)["screen"]
    steps = api.list_steps(application_id)
    error = ""
    if screen is None:
        errors = [s["detail"] for s in steps if s["kind"] == "error"]
        error = errors[-1][:300] if errors else "no screen"
    checks = check(expected, screen)
    return {
        "application_id": application_id,
        "difficulty": expected["difficulty"],
        "expected": expected["decision"],
        "decision": screen["decision"] if screen else "no screen",
        "score": screen["score"] if screen else None,
        "checks": checks,
        "right": all(v is not False for v in checks.values()),
        "seconds": seconds,
        "input_tokens": sum(u["input_tokens"] for u in usage.usage_metadata.values()),
        "output_tokens": sum(u["output_tokens"] for u in usage.usage_metadata.values()),
        "error": error,
        **tool_counts(steps),
    }


def benchmark(
    database: Path, key: list[dict[str, Any]], llm: BaseChatModel | None = None
) -> list[dict[str, Any]]:
    """Screen each application in the key on a fresh database, one by one."""
    database.unlink(missing_ok=True)
    os.environ.pop("DATABASE_URL", None)  # its own SQLite database, never Supabase
    os.environ["RESUMESCREENER_DB"] = str(database)
    db.init()
    client = TestClient(app)
    api.backend = lambda: nullcontext(client)  # pyright: ignore[reportAttributeAccessIssue]
    rows = []
    for expected in key:
        row = screen_one(expected, llm)
        print(
            f"{row['application_id']}  {row['decision']:<9} {row['seconds']:>6}s  "
            f"{row['input_tokens']:>7} in  "
            f"{'right' if row['right'] else 'wrong'}  {row['error'][:80]}"
        )
        rows.append(row)
    return rows


def main() -> None:
    load_dotenv(override=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True, help='such as "qwen3.5:4b, Ollama"')
    parser.add_argument(
        "--where", required=True, help='such as "This Mac" or "RTX A5000"'
    )
    parser.add_argument("--hourly-cost", type=float, default=0.0)
    parser.add_argument("--startup-seconds", type=float, default=0.0)
    parser.add_argument("--tiny", action="store_true", help="only the 5 tiny cases")
    args = parser.parse_args()

    key = [
        e
        for e in json.loads(KEY.read_text(encoding="utf-8"))
        if e["tiny"] or not args.tiny
    ]
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = slug(args.label) + ("-tiny" if args.tiny else "")
    started = datetime.now(UTC).isoformat(timespec="seconds")
    start = time.perf_counter()
    rows = benchmark(RESULTS / f"{name}.db", key)
    total = round(time.perf_counter() - start, 1)
    billed = total + args.startup_seconds
    result = {
        "label": args.label,
        "where": args.where,
        "model": models.model().model_name,
        "started": started,
        "tiny": args.tiny,
        "hourly_cost": args.hourly_cost,
        "startup_seconds": args.startup_seconds,
        "total_seconds": total,
        "cost": round(args.hourly_cost * billed / 3600, 4),
        "rows": rows,
    }
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    right = sum(r["right"] for r in rows)
    cost = result["cost"]
    tokens = sum(r["input_tokens"] for r in rows) // len(rows)
    print(
        f"\n{args.label}: {right}/{len(rows)} right in {total:.0f}s, ${cost:.4f}, "
        f"{tokens} input tokens per application"
    )
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
