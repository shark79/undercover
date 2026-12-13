import pytest
from pydantic import ValidationError

from labs.week2day1_months import Role, count_months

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
