"""Evaluation set for the AI matching (#34): saved team lists, scored for the AI and the fallback.

The scenarios are made-up teams around New Haven: a preferred course and coordinates, nothing
else (no names, emails or addresses). The scoring is pure Python, so it runs without a
database. A run with the real AI happens only when a staff member clicks "Run with AI" on the
evaluation page, one scenario per click, at most DAILY_AI_RUNS a day, because every run calls
OpenRouter on the team's key. Tests always mock the AI.
"""

import os
import random
import time
from dataclasses import dataclass

from recipes.openrouter import DEFAULT_MODEL, reasoning_setting

from .distances import distance_km
from .rules import COURSES, NO_PREFERENCE, Plan, check_plan, fallback_plan

DAILY_AI_RUNS = 20

# Rough centres of New Haven neighbourhoods (latitude, longitude).
YALE = (41.3110, -72.9267)
EAST_ROCK = (41.3240, -72.9115)
WOOSTER_SQUARE = (41.3040, -72.9160)
WESTVILLE = (41.3300, -72.9640)
FAIR_HAVEN = (41.3100, -72.8920)


@dataclass(frozen=True)
class ScenarioTeam:
    preferred_course: str
    latitude: float | None
    longitude: float | None

    @property
    def point(self):
        if self.latitude is None or self.longitude is None:
            return None
        return self.latitude, self.longitude


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    description: str
    teams: tuple[ScenarioTeam, ...]

    @property
    def preferences(self):
        """Preferred courses in team-number order (team 1 first), as the AI prompt wants them."""
        return [team.preferred_course for team in self.teams]


@dataclass(frozen=True)
class Score:
    valid: bool
    total_km: float | None = None  # all known legs, summed over every team
    longest_leg_km: float | None = None
    unknown_legs: int = 0  # legs where a host has no coordinates
    preference_hits: int = 0  # hosts who cook the course they asked for
    preference_wishes: int = 0  # teams that asked for a course at all


PREFERENCE_CYCLE = ("starter", "main", "dessert", NO_PREFERENCE)


def _around(rng, centre, spread_km):
    """A point within about `spread_km` of `centre` (1 km ≈ 0.009° latitude, 0.012° longitude here)."""
    lat, lon = centre
    return (
        round(lat + rng.uniform(-spread_km, spread_km) * 0.009, 5),
        round(lon + rng.uniform(-spread_km, spread_km) * 0.012, 5),
    )


def _teams(key, areas, preferences, *, spread_km=0.6, missing=()):
    """Teams spread over `areas` (one centre per team), the same every time for the same key."""
    rng = random.Random(key)
    teams = []
    for number, (centre, wish) in enumerate(zip(areas, preferences, strict=True), start=1):
        lat, lon = _around(rng, centre, spread_km)
        if number in missing:
            lat = lon = None
        teams.append(ScenarioTeam(wish, lat, lon))
    return tuple(teams)


def _cycle(n):
    return [PREFERENCE_CYCLE[i % len(PREFERENCE_CYCLE)] for i in range(n)]


SCENARIOS = (
    Scenario(
        "compact-9",
        "9 teams close together",
        "The smallest dinner we allow, all teams within a few blocks of campus.",
        _teams("compact-9", [YALE] * 9, _cycle(9)),
    ),
    Scenario(
        "two-areas-12",
        "12 teams in two neighbourhoods",
        "6 teams in East Rock and 6 in Westville, about 4 km apart. A good plan keeps walks inside each area.",
        _teams("two-areas-12", [EAST_ROCK] * 6 + [WESTVILLE] * 6, _cycle(12)),
    ),
    Scenario(
        "spread-15",
        "15 teams spread out",
        "3 teams each around Yale, East Rock, Wooster Square, Westville and Fair Haven.",
        _teams("spread-15", [YALE, EAST_ROCK, WOOSTER_SQUARE, WESTVILLE, FAIR_HAVEN] * 3, _cycle(15)),
    ),
    Scenario(
        "dessert-rush-18",
        "18 teams, most want dessert",
        "12 of 18 teams want to host dessert, but only 6 can. Downtown, East Rock and Wooster Square.",
        _teams(
            "dessert-rush-18",
            [YALE, EAST_ROCK, WOOSTER_SQUARE] * 6,
            ["dessert"] * 12 + ["starter", "starter", "main", "main", NO_PREFERENCE, NO_PREFERENCE],
        ),
    ),
    Scenario(
        "missing-coordinates-12",
        "12 teams, 2 without coordinates",
        "Downtown teams where 2 addresses couldn't be looked up, so some distances are unknown.",
        _teams("missing-coordinates-12", [YALE, WOOSTER_SQUARE] * 6, _cycle(12), missing=(4, 9)),
    ),
)

SCENARIOS_BY_KEY = {scenario.key: scenario for scenario in SCENARIOS}


def distance_rows(scenario):
    """The n×n km matrix for the prompt, rounded to 0.1 like `ai._distance_rows`; None where unknown."""
    points = [team.point for team in scenario.teams]
    rows = []
    for i, a in enumerate(points):
        row = []
        for j, b in enumerate(points):
            if i == j:
                row.append(0.0)
            elif a is None or b is None:
                row.append(None)
            else:
                row.append(round(distance_km(a, b), 1))
        rows.append(row)
    return rows


def score_plan(plan: Plan | None, scenario) -> Score:
    """How good `plan` (in team numbers 1..n) is for `scenario`.

    Every team walks from its starter table to its main table and on to its dessert table. A
    leg is the straight-line km between the two hosts' homes (0 if it's the same home). Legs
    with an unknown point are counted in `unknown_legs` and left out of the km.
    """
    numbers = list(range(1, len(scenario.teams) + 1))
    if plan is None or check_plan(numbers, plan):
        return Score(valid=False)
    host_of = {}  # (team, course) -> host team number
    hits = 0
    for course in COURSES:
        for host, guests in plan[course]:
            host_of[(host, course)] = host
            for guest in guests:
                host_of[(guest, course)] = host
            if scenario.teams[host - 1].preferred_course == course:
                hits += 1
    total, longest, unknown = 0.0, 0.0, 0
    for team in numbers:
        stops = [host_of[(team, course)] for course in COURSES]
        for here, there in zip(stops, stops[1:]):
            if here == there:
                continue
            a, b = scenario.teams[here - 1].point, scenario.teams[there - 1].point
            if a is None or b is None:
                unknown += 1
                continue
            km = distance_km(a, b)
            total += km
            longest = max(longest, km)
    wishes = sum(1 for team in scenario.teams if team.preferred_course in COURSES)
    return Score(
        valid=True,
        total_km=round(total, 2),
        longest_leg_km=round(longest, 2),
        unknown_legs=unknown,
        preference_hits=hits,
        preference_wishes=wishes,
    )


def fallback_score(scenario) -> Score:
    """The fixed rotation's score: free, no AI involved."""
    numbers = list(range(1, len(scenario.teams) + 1))
    preferences = dict(zip(numbers, scenario.preferences, strict=True))
    return score_plan(fallback_plan(numbers, preferences), scenario)


def model_name():
    """The model `chat_json` will use (OPENROUTER_MODEL or the code default), with its thinking setting."""
    model = os.environ.get("OPENROUTER_MODEL", "").strip() or DEFAULT_MODEL
    reasoning = reasoning_setting()
    effort = "off" if reasoning.get("enabled") is False else reasoning["effort"]
    return f"{model} (thinking {effort})"


def start_of_today():
    from django.utils import timezone

    return timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)


def ai_runs_left_today():
    from .models import EvaluationRun

    used = EvaluationRun.objects.filter(created_at__gte=start_of_today()).count()
    return max(0, DAILY_AI_RUNS - used)


def run_with_ai(scenario):
    """Ask the real AI for a plan for `scenario`, score it next to the fallback and store the run.

    Costs one or two OpenRouter calls. The caller checks `ai_runs_left_today()` first.
    """
    from .ai import SOURCE_AI, SOURCE_FALLBACK, propose_from_data
    from .models import EvaluationRun

    started = time.monotonic()
    plan, reason, calls = propose_from_data(scenario.preferences, distance_rows(scenario))
    seconds = time.monotonic() - started
    ai = score_plan(plan, scenario)
    fallback = fallback_score(scenario)
    return EvaluationRun.objects.create(
        scenario=scenario.key,
        model_name=model_name(),
        source=SOURCE_AI if ai.valid else SOURCE_FALLBACK,
        notes=reason,
        ai_calls=calls,
        seconds=round(seconds, 1),
        ai_km=ai.total_km,
        ai_longest_leg_km=ai.longest_leg_km,
        ai_unknown_legs=ai.unknown_legs if ai.valid else None,
        ai_preference_hits=ai.preference_hits if ai.valid else None,
        fallback_km=fallback.total_km,
        fallback_longest_leg_km=fallback.longest_leg_km,
        fallback_unknown_legs=fallback.unknown_legs,
        fallback_preference_hits=fallback.preference_hits,
    )


def summary(runs, scenario):
    """Per-scenario totals over stored runs, for the page."""
    runs = [run for run in runs if run.scenario == scenario.key]
    valid = [run for run in runs if run.ai_valid]
    return {
        "runs": len(runs),
        "valid": len(valid),
        "valid_percent": round(100 * len(valid) / len(runs)) if runs else None,
        "avg_ai_km": round(sum(run.ai_km for run in valid) / len(valid), 1) if valid else None,
        "avg_ai_longest_km": round(sum(run.ai_longest_leg_km for run in valid) / len(valid), 1) if valid else None,
        "avg_ai_hits": round(sum(run.ai_preference_hits for run in valid) / len(valid), 1) if valid else None,
    }
