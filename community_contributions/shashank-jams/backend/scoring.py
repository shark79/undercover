"""The rubric's arithmetic and the K4 knock-out, from screening_rubric.md."""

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
CRITICAL_BAR = 3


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
