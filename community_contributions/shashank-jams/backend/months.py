"""Company XYZ's rules for counting months of experience for K1 and K2.

The rules come from section 3 of data/screening_rubric.md: count each role from its
start month to its end month, both included; "present" counts to the application date;
overlapping months count once; internships and part-time roles count half; contract,
freelance and founder roles count in full; coursework, bootcamps and personal projects
count for nothing. A years-only date is read both ways, and a knock-out that the two
readings put on different sides of its threshold is unclear. A role with a missing date
is sure of only its one known month. With no end, it can run at most to the application
date; with no start, its length is open, so a knock-out its sure months don't reach is
unclear.
"""

from backend.schemas import Count, Role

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
    """Every month a role covers, both ends included. With one date missing, the
    shortest reading is the known month alone; with no end, the longest runs to the
    application date."""
    first = role.start or role.end
    last = role.end or ("present" if longest else role.start)
    if first is None or last is None:
        return []
    month = month_of(first, True, longest, today)
    end = month_of(last, False, longest, today)
    # A years-only date's shortest reading never makes a role end before it starts.
    if "-" not in first:
        month = min(month, end)
    if "-" not in last and last != "present":
        end = max(end, month)
    months = []
    while month <= end:
        months.append(month)
        year, number = month
        month = (year + 1, 1) if number == 12 else (year, number + 1)  # noqa: PLR2004
    return months


def line(role: Role, covered: int, added: float) -> str:
    """One role's line in a calculation."""
    if role.start is None and role.end is None:
        return f"{role.title}, no dates, {role.kind}: not counted"
    start, end = role.start or "no start date", role.end or "no end date"
    return (
        f"{role.title}, {start} to {end}, {role.kind}: {covered} months, adds {added:g}"
    )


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
        line(role, len(months_of(role, longest, today)), added[index])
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
        is_open = any(r.start is None and WEIGHT[r.kind] for r in group)
        longest = None if is_open else total(group, True, today)[0]
        if shortest >= threshold:
            result = "pass"
        elif longest is None or longest >= threshold:
            result = "unclear"
        else:
            result = "fail"
        counts[knockout] = Count(
            months=None if result == "unclear" else shortest,
            shortest=shortest,
            longest=longest,
            threshold=threshold,
            result=result,
            calculation=lines,
        )
    return counts
