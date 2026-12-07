"""Stored matching plans (#17). Contract 5.2 of docs/sprint-3-plan.md."""

from django.db import models, transaction
from django.db.models import Q

from .rules import COURSES, Plan, check_plan


class MatchPlan(models.Model):
    """One proposed or published plan for a dinner: who hosts which course and who eats where."""

    class Status(models.TextChoices):
        DRAFT = "draft"
        PUBLISHED = "published"

    class Source(models.TextChoices):
        AI = "ai", "AI"
        FALLBACK = "fallback", "Fallback rotation"

    dinner = models.ForeignKey("dinners.Dinner", on_delete=models.CASCADE, related_name="match_plans")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    source = models.CharField(max_length=20, choices=Source.choices)
    notes = models.TextField(blank=True)  # why the fallback was used, if it was
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["dinner"],
                condition=Q(status="published"),
                name="one_published_plan_per_dinner",
            ),
        ]

    def __str__(self):
        return f"{self.dinner.title}: {self.get_status_display()} plan ({self.get_source_display()})"

    @property
    def is_published(self):
        return self.status == self.Status.PUBLISHED

    def as_plan(self) -> Plan:
        """The stored stops as a rules.Plan, so check_plan can look at it again."""
        plan: Plan = {course: [] for course in COURSES}
        for stop in self.stops.prefetch_related("guest_teams").order_by("id"):
            guests = tuple(sorted(team.pk for team in stop.guest_teams.all()))
            plan[stop.course].append((stop.host_team_id, guests))
        return plan


class Stop(models.Model):
    """One table: a host team cooks one course for two guest teams."""

    class Course(models.TextChoices):
        STARTER = "starter"
        MAIN = "main"
        DESSERT = "dessert"

    plan = models.ForeignKey(MatchPlan, on_delete=models.CASCADE, related_name="stops")
    course = models.CharField(max_length=20, choices=Course.choices)
    host_team = models.ForeignKey("teams.Team", on_delete=models.CASCADE, related_name="hosted_stops")
    guest_teams = models.ManyToManyField("teams.Team", related_name="guest_stops")  # exactly 2

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.get_course_display()} at team {self.host_team_id}"


def save_plan(dinner, plan: Plan, source, notes="") -> MatchPlan:
    """Store `plan` as a new draft for `dinner` after check_plan passes; ValueError otherwise.

    The plan is checked against the dinner's matched teams (registered and
    complete), so a plan that leaves one out or adds a stranger is rejected.
    """
    from .services import matched_teams  # services imports this module

    if source not in MatchPlan.Source.values:
        raise ValueError(f"Unknown plan source {source!r}.")
    team_ids = list(matched_teams(dinner).values_list("pk", flat=True))
    errors = check_plan(team_ids, plan)
    if errors:
        raise ValueError("The plan breaks the rules: " + " ".join(errors))

    with transaction.atomic():
        match_plan = MatchPlan.objects.create(dinner=dinner, source=source, notes=notes)
        for course in COURSES:
            for host, guests in plan[course]:
                stop = Stop.objects.create(plan=match_plan, course=course, host_team_id=host)
                stop.guest_teams.set(guests)
    return match_plan


class EvaluationRun(models.Model):
    """One "Run with AI" click on the evaluation page (#34): the AI's plan for a saved scenario,
    scored next to the fallback rotation. The scenarios live in code (`matching/evaluation.py`)."""

    scenario = models.CharField(max_length=40)  # a key of evaluation.SCENARIOS_BY_KEY
    model_name = models.CharField(max_length=100)  # the OpenRouter model asked
    source = models.CharField(max_length=20, choices=MatchPlan.Source.choices)  # "ai" = the AI's plan was valid
    notes = models.TextField(blank=True)  # why the AI's plan wasn't used, if it wasn't
    ai_calls = models.PositiveSmallIntegerField(default=0)
    seconds = models.FloatField(default=0)
    ai_km = models.FloatField(null=True, blank=True)
    ai_longest_leg_km = models.FloatField(null=True, blank=True)
    ai_unknown_legs = models.PositiveSmallIntegerField(null=True, blank=True)
    ai_preference_hits = models.PositiveSmallIntegerField(null=True, blank=True)
    fallback_km = models.FloatField()
    fallback_longest_leg_km = models.FloatField()
    fallback_unknown_legs = models.PositiveSmallIntegerField(default=0)
    fallback_preference_hits = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.scenario} with {self.model_name}: {self.get_source_display()}"

    @property
    def ai_valid(self):
        return self.source == MatchPlan.Source.AI
