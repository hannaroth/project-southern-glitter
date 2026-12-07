from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Dinner(models.Model):
    title = models.CharField(max_length=200)
    theme = models.CharField(max_length=200)
    date = models.DateField()
    starter_time = models.TimeField()
    main_time = models.TimeField()
    dessert_time = models.TimeField()
    after_party_name = models.CharField(max_length=200)
    after_party_address = models.CharField(max_length=255)
    # Where the after-party is on the My Dinner map (#18); optional, no map marker without them.
    after_party_latitude = models.FloatField(null=True, blank=True)
    after_party_longitude = models.FloatField(null=True, blank=True)
    # Empty = no limit: then nobody is ever waitlisted (#81). Nullable also keeps old code's inserts working.
    team_cap = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    signup_deadline = models.DateTimeField()
    # Who runs this dinner (#81): the organizer who created it. Null for dinners made by our
    # team (staff manage every dinner anyway). Nullable so the old code, still serving while
    # a deploy migrates, can keep inserting dinners without it.
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="organized_dinners",
        editable=False,
    )

    class Meta:
        ordering = ["date", "title"]

    def __str__(self):
        return f"{self.title} ({self.date:%Y-%m-%d})"

    def clean(self):
        super().clean()
        errors = {}
        times = [self.starter_time, self.main_time, self.dessert_time]
        if None not in times:
            if not self.starter_time < self.main_time:
                errors["main_time"] = "The main course must start after the starter."
            if not self.main_time < self.dessert_time:
                errors["dessert_time"] = "The dessert must start after the main course."
        if self.signup_deadline is not None and self.date is not None:
            deadline_day = timezone.localtime(self.signup_deadline).date()
            if not deadline_day < self.date:
                errors["signup_deadline"] = "The sign-up deadline must be before the dinner date."
        if errors:
            raise ValidationError(errors)
