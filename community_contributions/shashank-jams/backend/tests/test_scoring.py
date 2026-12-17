import pytest

from backend.schemas import Answer
from backend.scoring import band, check, k4, mistake_cost, score


def answers(sq1, sq2):
    return [
        Answer(question_id="SQ1", answer=sq1),
        Answer(question_id="SQ2", answer=sq2),
    ]


def test_all_threes_score_sixty():
    assert score({f"C{i}": 3 for i in range(1, 9)}) == 60.0


def test_all_fives_score_one_hundred():
    assert score({f"C{i}": 5 for i in range(1, 9)}) == 100.0


def test_mixed_score():
    ratings = {"C1": 4, "C2": 2, "C3": 4, "C4": 3, "C5": 5, "C6": 1, "C7": 3, "C8": 0}
    # 16 + 4.8 + 12 + 7.2 + 13 + 2.4 + 6 + 0
    assert score(ratings) == 61.4


@pytest.mark.parametrize(
    ("sq1", "sq2", "expected"),
    [
        ("yes", "no", "pass"),
        ("no", "no", "fail"),
        ("yes", "yes", "fail"),
        ("yes", "", "unclear"),
        ("no", "", "unclear"),
        ("", "yes", "unclear"),
    ],
)
def test_k4(sq1, sq2, expected):
    assert k4(answers(sq1, sq2)) == expected


def test_k4_on_the_queue(client):
    def from_queue(application_id):
        body = client.get(f"/api/applications/{application_id}").json()
        return k4([Answer(**a) for a in body["screening_answers"]])

    assert from_queue("APP-5001") == "pass"
    assert from_queue("APP-5009") == "fail"
    assert from_queue("APP-5010") == "fail"
    assert from_queue("APP-5020") == "unclear"


def test_band_edges_and_check_live_in_the_backend():
    assert [band(s) for s in (59.9, 60.0, 79.9, 80.0)] == [
        "<60",
        "60-79",
        "60-79",
        "80+",
    ]
    expected = {
        "decision": "approve",
        "knockouts": {"K1": "pass"},
        "critical": None,
        "score_band": None,
    }
    assert check(expected, None) == {
        "decision": False,
        "knockouts": False,
        "critical": None,
        "score_band": None,
    }


@pytest.mark.parametrize(
    ("recruiter", "agent", "cost"),
    [
        ("approve", "approve", 0),
        ("reject", "reject", 0),
        ("hold", "hold", 0),
        ("approve", "reject", 2000),
        ("hold", "reject", 2000),
        ("reject", "approve", 150),
        ("hold", "approve", 150),
        ("approve", "hold", 40),
        ("reject", "hold", 40),
    ],
)
def test_the_cost_of_each_mistake(recruiter, agent, cost):
    assert mistake_cost(recruiter, agent) == cost
