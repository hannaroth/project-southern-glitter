from django import forms
from django.utils.html import format_html

from .models import DIET_CHOICES, VIBE_DEFAULT, VIBE_HIGH_LABEL, VIBE_LOW_LABEL, Team


class VibeSlider(forms.NumberInput):
    """A 1 to 5 range slider with its two end labels, tied to the input for screen readers."""

    input_type = "range"

    def render(self, name, value, attrs=None, renderer=None):
        attrs = dict(attrs or {})
        field_id = attrs.get("id", f"id_{name}")
        attrs["aria-describedby"] = f"{field_id}_low {field_id}_high"
        attrs["step"] = 1
        slider = super().render(name, value, attrs, renderer)
        return format_html(
            '{}<span class="vibe-labels"><small id="{}_low">1: {}</small><small id="{}_high">5: {}</small></span>',
            slider,
            field_id,
            VIBE_LOW_LABEL,
            field_id,
            VIBE_HIGH_LABEL,
        )


class TeamSignupForm(forms.ModelForm):
    dietary_restrictions = forms.MultipleChoiceField(
        choices=DIET_CHOICES,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Dietary restrictions",
    )
    # Left out or empty: the team gets the default vibe, 3.
    vibe = forms.IntegerField(
        min_value=1, max_value=5, initial=VIBE_DEFAULT, required=False, widget=VibeSlider, label="Vibe check"
    )

    def clean_vibe(self):
        vibe = self.cleaned_data["vibe"]
        return VIBE_DEFAULT if vibe is None else vibe

    class Meta:
        model = Team
        fields = ("address", "dietary_restrictions", "dietary_notes", "preferred_course", "vibe")
        labels = {
            "address": "Our address (where we host our course)",
            "dietary_notes": "Other dietary needs",
            "preferred_course": "Course we'd like to host",
        }
        widgets = {"preferred_course": forms.RadioSelect}


class VibeForm(forms.ModelForm):
    """Changing the vibe of an existing team (#82); the value is required here."""

    vibe = forms.IntegerField(min_value=1, max_value=5, widget=VibeSlider, label="Vibe check")

    class Meta:
        model = Team
        fields = ("vibe",)
