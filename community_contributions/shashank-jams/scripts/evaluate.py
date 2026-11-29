"""Check the stored screens against the recruiters' answer key, per rubric section 8.

Run it from this folder with the backend running: uv run scripts/evaluate.py [--tiny]
It is the only code that reads data/evals/. The agent never sees it.
"""

import argparse
import json
from pathlib import Path
from typing import Any

import httpx

KEY = Path(__file__).resolve().parent.parent / "data" / "evals" / "decisions.json"
CHECKS = ("decision", "knockouts", "critical", "score_band")
APPROVE_SCORE = 60
STRONG_SCORE = 80


def band(score: float) -> str:
    """Return the rubric's score band: <60, 60-79 or 80+."""
    if score < APPROVE_SCORE:
        return "<60"
    return "60-79" if score < STRONG_SCORE else "80+"


def check(expected: dict[str, Any], screen: dict[str, Any] | None) -> dict[str, Any]:
    """Return each check as True, False, or None when the key has no expected value."""
    skipped = {
        "critical": expected["critical"] is None,
        "score_band": expected["score_band"] is None,
    }
    if screen is None:
        return {c: None if skipped.get(c) else False for c in CHECKS}
    return {
        "decision": screen["decision"] == expected["decision"],
        "knockouts": all(
            screen["knockouts"][k] == v
            for k, v in expected["knockouts"].items()
            if v is not None
        ),
        "critical": None
        if skipped["critical"]
        else all(
            abs(screen["ratings"][c]["rating"] - v) <= 1
            for c, v in expected["critical"].items()
        ),
        "score_band": None
        if skipped["score_band"]
        else band(screen["score"]) == expected["score_band"],
    }


def evaluate(
    key: list[dict[str, Any]], screens: dict[str, dict[str, Any] | None], tiny: bool
) -> list[str]:
    """Return a line per application, then the share right on each check and overall."""
    cases = [e for e in key if e["tiny"] or not tiny]
    lines, results = [], []
    for expected in cases:
        screen = screens.get(expected["application_id"])
        result = check(expected, screen)
        results.append(result)
        failed = [c for c in CHECKS if result[c] is False]
        verdict = "right" if not failed else "wrong: " + ", ".join(failed)
        if screen is None:
            verdict = "wrong: no screen"
        lines.append(f"{expected['application_id']}  {verdict}")
    lines.append("")
    for name in CHECKS:
        judged = [r[name] for r in results if r[name] is not None]
        lines.append(f"{name:<11} {share(sum(judged), len(judged))}")
    right = sum(all(v is not False for v in r.values()) for r in results)
    lines.append(f"{'overall':<11} {share(right, len(results))}")
    return lines


def share(right: int, total: int) -> str:
    """Format a count right out of a total, with the percentage."""
    percent = 100 * right / total if total else 0
    return f"{right}/{total} ({percent:.0f}%)"


def stored_screens(base_url: str, ids: list[str]) -> dict[str, dict[str, Any] | None]:
    """Fetch each application's stored screen from the backend."""
    with httpx.Client(base_url=base_url, timeout=10) as client:
        return {i: client.get(f"/api/applications/{i}").json()["screen"] for i in ids}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tiny", action="store_true", help="only the 5 tiny cases")
    parser.add_argument("--backend", default="http://localhost:8100")
    args = parser.parse_args()
    key = json.loads(KEY.read_text(encoding="utf-8"))
    screens = stored_screens(args.backend, [e["application_id"] for e in key])
    print("\n".join(evaluate(key, screens, args.tiny)))


if __name__ == "__main__":
    main()
