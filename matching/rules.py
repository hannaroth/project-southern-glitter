"""The rules of a running dinner, and a plan that always follows them (#29, #30).

Contract 5.1 of docs/sprint-3-plan.md. Pure Python, no database, so the AI
proposal (#33) and the admin flow (#17) can both check any plan the same way.

A plan says, for each course, which team hosts each table and which two teams
are its guests:

    {"starter": [(host, (guest, guest)), ...], "main": [...], "dessert": [...]}

Team ids are Team.pk. With n teams there are n/3 tables per course.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import combinations

COURSES = ("starter", "main", "dessert")
NO_PREFERENCE = "no_preference"
MIN_TEAMS = 9

Table = tuple[int, tuple[int, int]]
Plan = dict[str, list[Table]]


def team_count_problem(n: int) -> str | None:
    """Why `n` teams can't be matched, or None if they can."""
    if n < MIN_TEAMS:
        return f"A running dinner needs at least {MIN_TEAMS} complete teams; there are {n}."
    if n % 3:
        need = 3 - n % 3
        return (
            f"The number of teams must be a multiple of 3; there are {n}. "
            f"Add {need} team{'s' if need > 1 else ''} or remove {n % 3}."
        )
    return None


def _is_team_id(value) -> bool:
    """Team ids are plain ints; bools, strings and floats from LLM JSON are rejected."""
    return isinstance(value, int) and not isinstance(value, bool)


def check_plan(team_ids: Sequence[int], plan: Plan) -> list[str]:
    """Human-readable rule violations; an empty list means the plan is valid.

    Rules: at least 9 teams and a multiple of 3; each course has n/3 tables of
    one host and two guests; every team hosts exactly one course and is a guest
    at the other two; only known teams appear; no two teams meet twice.
    Never raises: malformed input (e.g. parsed LLM JSON with string ids or a
    course that isn't a list) is reported as a violation.
    """
    errors = []
    try:
        teams = list(team_ids)
    except TypeError:
        return ["The team list must be a list of team ids."]
    bad_ids = [t for t in teams if not _is_team_id(t)]
    if bad_ids:
        return [f"The team list contains values that are not team ids: {bad_ids[:5]!r}."]
    if len(set(teams)) != len(teams):
        errors.append("The team list contains duplicates.")
    problem = team_count_problem(len(set(teams)))
    if problem:
        errors.append(problem)
    if not isinstance(plan, Mapping):
        return errors + ["The plan must map each course to its tables."]

    known = set(teams)
    missing = [c for c in COURSES if c not in plan]
    extra = [c for c in plan if c not in COURSES]
    if missing:
        errors.append(f"Missing course(s): {', '.join(missing)}.")
    if extra:
        errors.append(f"Unknown course(s): {', '.join(map(str, extra))}.")

    hosts = Counter()
    meetings = Counter()
    for course in COURSES:
        tables = plan.get(course)
        if tables is None:
            continue
        if not isinstance(tables, (list, tuple)):
            errors.append(f"{course}: must be a list of tables.")
            continue
        expected_tables = len(known) // 3
        if len(tables) != expected_tables:
            errors.append(f"{course}: {len(tables)} tables, expected {expected_tables}.")
        seen_this_course = Counter()
        for index, table in enumerate(tables, start=1):
            try:
                host, guests = table
                guests = tuple(guests)
            except (TypeError, ValueError):
                errors.append(f"{course} table {index}: must be (host, (guest, guest)).")
                continue
            if len(guests) != 2:
                errors.append(f"{course} table {index}: needs exactly 2 guests, has {len(guests)}.")
            people = (host, *guests)
            not_ids = [p for p in people if not _is_team_id(p)]
            if not_ids:
                for p in not_ids:
                    errors.append(f"{course} table {index}: {p!r} must be a team id (a whole number).")
                continue
            for team in people:
                if team not in known:
                    errors.append(f"{course} table {index}: unknown team {team!r}.")
                seen_this_course[team] += 1
            hosts[host] += 1
            for a, b in combinations(people, 2):
                if a != b:
                    meetings[frozenset((a, b))] += 1
        for team in sorted(known):
            count = seen_this_course[team]
            if count == 0:
                errors.append(f"{course}: team {team} has no seat.")
            elif count > 1:
                errors.append(f"{course}: team {team} is seated {count} times.")

    for team in sorted(known):
        if hosts[team] != 1:
            errors.append(f"Team {team} hosts {hosts[team]} courses instead of exactly 1.")
    for pair, count in sorted(meetings.items(), key=lambda item: sorted(item[0])):
        if count > 1:
            a, b = sorted(pair)
            errors.append(f"Teams {a} and {b} meet {count} times.")
    return errors


# Offsets of the fixed rotation. With k tables per course and the teams split
# into host groups A (starter), B (main) and C (dessert) of size k:
#   starter at A[i]: guests B[i-3], C[i-3]
#   main    at B[i]: guests A[i+1], C[i-1]
#   dessert at C[i]: guests A[i+1], B[i-1]
# The index differences of every pair that meets are, mod k:
#   A-B: {-3, -1, -2}   A-C: {-3, -2, -1}   B-C: {0, -1, 1}
# Each set has three distinct values for every k >= 3, so no two teams ever
# meet twice; teams in the same group are never at the same table.
_STARTER_GUESTS = (-3, -3)
_MAIN_GUESTS = (1, -1)
_DESSERT_GUESTS = (1, -1)


def _host_groups(teams: list[int], preferences: Mapping[int, str]) -> dict[str, list[int]]:
    """Split teams into three equal host groups, honouring preferences where there is room."""
    size = len(teams) // 3
    groups = {course: [] for course in COURSES}
    flexible = []
    for team in teams:
        wish = preferences.get(team, NO_PREFERENCE)
        if wish in groups and len(groups[wish]) < size:
            groups[wish].append(team)
        else:
            flexible.append(team)
    for course in COURSES:
        while len(groups[course]) < size:
            groups[course].append(flexible.pop(0))
    return groups


def fallback_plan(team_ids: Sequence[int], preferences: Mapping[int, str] | None = None) -> Plan:
    """A valid plan from a fixed rotation, the same every time for the same input.

    `preferences` maps team id to its preferred course ("starter", "main",
    "dessert" or "no_preference"). Teams get the course they asked for while
    that course still has room, in team-id order; everyone else fills the gaps.
    Raises ValueError unless there are at least 9 distinct teams, a multiple of 3.
    """
    ids = list(team_ids)  # read once, so iterators work too
    teams = sorted(set(ids))
    if len(teams) != len(ids):
        raise ValueError("The team list contains duplicates.")
    problem = team_count_problem(len(teams))
    if problem:
        raise ValueError(problem)

    groups = _host_groups(teams, preferences or {})
    a, b, c = groups["starter"], groups["main"], groups["dessert"]
    k = len(a)
    plan: Plan = {
        "starter": [(a[i], (b[(i + _STARTER_GUESTS[0]) % k], c[(i + _STARTER_GUESTS[1]) % k])) for i in range(k)],
        "main": [(b[i], (a[(i + _MAIN_GUESTS[0]) % k], c[(i + _MAIN_GUESTS[1]) % k])) for i in range(k)],
        "dessert": [(c[i], (a[(i + _DESSERT_GUESTS[0]) % k], b[(i + _DESSERT_GUESTS[1]) % k])) for i in range(k)],
    }
    return plan
