import pytest
from pydantic import ValidationError

from backend.months import count_months
from backend.schemas import Role

TODAY = "2026-11-16"


def role(start, end, kind="full_time", engineering=True, ai=False):
    return Role.model_validate(
        {
            "title": "A role",
            "start": start,
            "end": end,
            "kind": kind,
            "engineering": engineering,
            "ai_shipped": ai,
        }
    )


def test_an_overlap_counts_once():
    roles = [
        role("2021-01", "2022-10"),
        role("2021-03", "2022-06", kind="contract"),
        role("2024-01", "2024-10"),
    ]
    k1 = count_months(roles, TODAY)["K1"]
    assert (k1.months, k1.result) == (32, "fail")
    assert k1.calculation[1].endswith("adds 0")


def test_part_time_counts_half():
    roles = [
        role("2024-01", "2024-12", kind="part_time", ai=True),
        role("2025-03", "2025-10", ai=True),
    ]
    k2 = count_months(roles, TODAY)["K2"]
    assert (k2.months, k2.result) == (14, "pass")


def test_a_years_only_role_that_passes_either_way():
    k1 = count_months([role("2019", "2023")], TODAY)["K1"]
    assert (k1.shortest, k1.longest, k1.result) == (38, 60, "pass")


def test_a_years_only_role_either_side_of_the_threshold_is_unclear():
    roles = [role("2025", "2026", ai=True)]
    k2 = count_months(roles, TODAY)["K2"]
    assert (k2.shortest, k2.longest, k2.result, k2.months) == (2, 23, "unclear", None)


def test_present_counts_to_the_application_date():
    k2 = count_months([role("2025-10", "present", ai=True)], TODAY)["K2"]
    assert k2.months == 14


def test_coursework_and_non_engineering_roles_count_for_nothing():
    roles = [
        role("2024-01", "2024-12", kind="coursework", ai=True),
        role("2023-01", "2023-12", engineering=False),
        role("2025-06", "2025-11", ai=True),
    ]
    counts = count_months(roles, TODAY)
    assert (counts["K1"].months, counts["K2"].months) == (6, 6)


def test_on_an_overlap_the_higher_weight_wins_whatever_the_order():
    roles = [
        role("2024-01", "2024-12", kind="part_time"),
        role("2023-01", "2025-12"),
    ]
    k1 = count_months(roles, TODAY)["K1"]
    assert k1.months == 36
    assert k1.calculation[0].endswith("adds 0")


def test_a_same_year_role_given_as_years_counts_at_least_a_month():
    k1 = count_months([role("2025", "2025")], TODAY)["K1"]
    assert (k1.shortest, k1.longest) == (1, 12)


def test_k2_counts_ai_roles_that_are_not_marked_engineering():
    roles = [role("2024-01", "2024-12", engineering=False, ai=True)]
    assert count_months(roles, TODAY)["K2"].months == 12


def test_a_start_in_another_format_is_refused():
    with pytest.raises(ValidationError):
        role("Feb 2024", "present")


def test_an_end_in_another_format_is_refused():
    with pytest.raises(ValidationError):
        role("2024-02", "Present")


def test_a_missing_start_leaves_a_knock_out_its_sure_months_dont_reach_unclear():
    roles = [role("2024-01", "2024-06", ai=True), role(None, "present", ai=True)]
    k2 = count_months(roles, TODAY)["K2"]
    assert (k2.shortest, k2.longest, k2.result, k2.months) == (7, None, "unclear", None)
    assert k2.calculation[1] == (
        "A role, no start date to present, full_time: 1 months, adds 1"
    )


def test_a_missing_date_does_not_matter_when_the_dated_roles_pass():
    roles = [role("2020-01", "2024-12"), role(None, None)]
    k1 = count_months(roles, TODAY)["K1"]
    assert (k1.months, k1.longest, k1.result) == (60, None, "pass")


def test_a_missing_end_runs_at_most_to_the_application_date():
    roles = [role("2024-01", "2024-10"), role("2025-06", None)]
    k1 = count_months(roles, TODAY)["K1"]
    assert (k1.shortest, k1.longest, k1.result) == (11, 28, "fail")
    assert k1.calculation[1] == (
        "A role, 2025-06 to no end date, full_time: 1 months, adds 1"
    )


def test_a_missing_end_that_could_reach_the_threshold_is_unclear():
    k2 = count_months([role("2025-06", None, ai=True)], TODAY)["K2"]
    assert (k2.shortest, k2.longest, k2.result) == (1, 18, "unclear")


def test_the_known_month_of_a_role_with_no_end_counts_for_sure():
    roles = [role("2025-01", "2025-11", ai=True), role("2026-10", None, ai=True)]
    k2 = count_months(roles, TODAY)["K2"]
    assert (k2.months, k2.result) == (12, "pass")


def test_undated_coursework_leaves_nothing_open():
    roles = [
        role("2024-01", "2024-03", ai=True),
        role(None, None, "coursework", ai=True),
    ]
    k2 = count_months(roles, TODAY)["K2"]
    assert (k2.longest, k2.result) == (3, "fail")
