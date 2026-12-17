import pytest

from backend.scoring import band, check
from scripts.evaluate import evaluate


def expected(
    application_id="APP-1", tiny=False, critical=None, score_band: str | None = "60-79"
):
    return {
        "application_id": application_id,
        "decision": "approve",
        "knockouts": {"K1": "pass", "K2": "pass", "K3": "pass", "K4": "pass"},
        "critical": {"C1": 4, "C3": 4} if critical is None else critical,
        "score_band": score_band,
        "tiny": tiny,
    }


def screen(decision="approve", c1=4, c3=4, score=72.4, k2="pass"):
    return {
        "decision": decision,
        "knockouts": {"K1": "pass", "K2": k2, "K3": "pass", "K4": "pass"},
        "ratings": {"C1": {"rating": c1}, "C3": {"rating": c3}},
        "score": score,
    }


@pytest.mark.parametrize(
    ("score", "label"),
    [(59.9, "<60"), (60.0, "60-79"), (79.9, "60-79"), (80.0, "80+")],
)
def test_band(score, label):
    assert band(score) == label


def test_a_right_screen():
    assert all(check(expected(), screen()).values())


def test_each_check_can_fail():
    assert not check(expected(), screen(decision="hold"))["decision"]
    assert not check(expected(), screen(k2="fail"))["knockouts"]
    assert not check(expected(), screen(c3=2))["critical"]
    assert check(expected(), screen(c1=5, c3=3))["critical"]
    assert not check(expected(), screen(score=85.0))["score_band"]


def test_null_checks_are_skipped():
    result = check(expected(score_band=None), screen(score=10.0))
    assert result["score_band"] is None
    nulled = expected()
    nulled["critical"] = None
    assert check(nulled, screen(c1=0, c3=0))["critical"] is None


def test_missing_screen_is_wrong():
    result = check(expected(score_band=None), None)
    assert result == {
        "decision": False,
        "knockouts": False,
        "critical": False,
        "score_band": None,
    }


def test_evaluate_report_and_tiny():
    key = [
        expected("APP-1", tiny=True),
        expected("APP-2"),
        expected("APP-3", tiny=True),
    ]
    screens = {"APP-1": screen(), "APP-2": screen(decision="reject"), "APP-3": None}
    lines = evaluate(key, screens, tiny=False)
    assert lines[:3] == [
        "APP-1  right",
        "APP-2  wrong: decision",
        "APP-3  wrong: no screen",
    ]
    assert lines[-1] == "overall     1/3 (33%)"
    assert "decision    1/3 (33%)" in lines
    tiny = evaluate(key, screens, tiny=True)
    assert [line.split()[0] for line in tiny[:2]] == ["APP-1", "APP-3"]
    assert tiny[-1] == "overall     1/2 (50%)"
