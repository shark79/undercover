"""The rubric's arithmetic and the K4 knock-out, from screening_rubric.md."""

from typing import Any

from backend.schemas import Answer, Outcome

WEIGHTS = {
    "C1": 20,
    "C2": 12,
    "C3": 15,
    "C4": 12,
    "C5": 13,
    "C6": 12,
    "C7": 10,
    "C8": 6,
}

APPROVE_SCORE = 60
STRONG_SCORE = 80
CRITICAL_BAR = 3
CHECKS = ("decision", "knockouts", "critical", "score_band")
# The agreed cost of the agent's mistake, by what it decided. A right decision
# costs nothing, and a recruiter's sign-off earns no credit.
MISTAKE_COST = {"reject": 2000, "approve": 150, "hold": 40}


def score(ratings: dict[str, int]) -> float:
    """Return the sum of weight times rating over 5, out of 100, to one decimal."""
    return round(sum(WEIGHTS[c] * ratings[c] / 5 for c in WEIGHTS), 1)


def ratings_of(ratings: dict[str, dict]) -> dict[str, int]:
    """Return just the rating for each criterion."""
    return {c: r["rating"] for c, r in ratings.items()}


def k4(answers: list[Answer]) -> Outcome:
    """Work authorization from SQ1 and SQ2: a blank answer is unclear."""
    given = {a.question_id: a.answer.strip().lower() for a in answers}
    sq1, sq2 = given.get("SQ1", ""), given.get("SQ2", "")
    if not sq1 or not sq2:
        return "unclear"
    if sq1 == "no" or sq2 == "yes":
        return "fail"
    return "pass"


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


def mistake_cost(recruiter: str, agent: str) -> int:
    """Return what the agent's decision costs against the recruiter's."""
    return 0 if agent == recruiter else MISTAKE_COST[agent]
