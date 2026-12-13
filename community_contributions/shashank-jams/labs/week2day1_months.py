"""Company XYZ's rules for counting months of experience for K1 and K2.

The rules come from section 3 of data/screening_rubric.md: count each role from its
start month to its end month, both included; "present" counts to the application date;
overlapping months count once; internships and part-time roles count half; contract,
freelance and founder roles count in full; coursework, bootcamps and personal projects
count for nothing. A years-only date is read both ways, and a knock-out that the two
readings put on different sides of its threshold is unclear.
"""

from typing import Literal

from pydantic import BaseModel, Field

THRESHOLDS = {"K1": 36, "K2": 12}
WEIGHT = {
    "full_time": 1.0,
    "contract": 1.0,
    "founder": 1.0,
    "internship": 0.5,
    "part_time": 0.5,
    "coursework": 0.0,
}

Month = tuple[int, int]


class Role(BaseModel):
    """One dated entry on a resume."""

    title: str = Field(description="The role and employer, as the resume gives them")
    start: str = Field(
        pattern=r"^\d{4}(-(0[1-9]|1[0-2]))?$",
        description="The start as YYYY-MM, or YYYY when the resume gives only the year",
    )
    end: str = Field(
        pattern=r"^(\d{4}(-(0[1-9]|1[0-2]))?|present)$",
        description="The end as YYYY-MM, YYYY when the resume gives only the year, "
        "or present",
    )
    kind: Literal[
        "full_time", "contract", "founder", "internship", "part_time", "coursework"
    ] = Field(
        description=(
            "full_time: a full-time job. contract: a contract or freelance role. "
            "founder: founding or co-founding a company. internship: an internship "
            "or co-op. part_time: a part-time role. coursework: a degree, course, "
            "bootcamp or personal project, even when listed under experience"
        )
    )
    engineering: bool = Field(
        description="True when the role is professional software engineering (K1)"
    )
    ai_shipped: bool = Field(
        description="True when the role's bullets show AI or ML shipped to real "
        "users (K2)"
    )


class Count(BaseModel):
    """One knock-out's count."""

    months: float | None = Field(
        description="The weighted months, or null when the knock-out is unclear"
    )
    shortest: float
    longest: float
    threshold: int
    result: Literal["pass", "fail", "unclear"]
    calculation: list[str]


def month_of(value: str, is_start: bool, longest: bool, today: Month) -> Month:
    """Read a date as a month; a years-only date takes either reading."""
    if value == "present":
        return today
    if "-" in value:
        year, month = value.split("-")
        return min((int(year), int(month)), today)
    year = int(value)
    first, last = (year, 1), (year, 12)
    if is_start:
        return first if longest else last
    return min(last if longest else first, today)


def months_of(role: Role, longest: bool, today: Month) -> list[Month]:
    """Every month a role covers, both ends included."""
    month = month_of(role.start, True, longest, today)
    end = month_of(role.end, False, longest, today)
    # A years-only date's shortest reading never makes a role end before it starts.
    if "-" not in role.start:
        month = min(month, end)
    if "-" not in role.end and role.end != "present":
        end = max(end, month)
    months = []
    while month <= end:
        months.append(month)
        year, number = month
        month = (year + 1, 1) if number == 12 else (year, number + 1)  # noqa: PLR2004
    return months


def total(roles: list[Role], longest: bool, today: Month) -> tuple[float, list[str]]:
    """Weighted months, each calendar month once at the highest weight of the roles
    covering it, and the months each role adds."""
    best: dict[Month, tuple[float, int]] = {}
    for index, role in enumerate(roles):
        for month in months_of(role, longest, today):
            weight = WEIGHT[role.kind]
            if month not in best or weight > best[month][0]:
                best[month] = (weight, index)
    added = [0.0] * len(roles)
    for weight, index in best.values():
        added[index] += weight
    lines = [
        f"{role.title}, {role.start} to {role.end}, {role.kind}: "
        f"{len(months_of(role, longest, today))} months, adds {added[index]:g}"
        for index, role in enumerate(roles)
    ]
    return sum(added), lines


def count_months(roles: list[Role], application_date: str) -> dict[str, Count]:
    """Count K1 (engineering roles) and K2 (roles that shipped AI or ML)."""
    year, month, _ = application_date.split("-")
    today = (int(year), int(month))
    engineering = [r for r in roles if r.engineering]
    groups = {"K1": engineering, "K2": [r for r in roles if r.ai_shipped]}
    counts = {}
    for knockout, group in groups.items():
        threshold = THRESHOLDS[knockout]
        shortest, lines = total(group, False, today)
        longest, _ = total(group, True, today)
        result = (
            "pass"
            if shortest >= threshold
            else "fail"
            if longest < threshold
            else "unclear"
        )
        counts[knockout] = Count(
            months=None if result == "unclear" else shortest,
            shortest=shortest,
            longest=longest,
            threshold=threshold,
            result=result,
            calculation=lines,
        )
    return counts
