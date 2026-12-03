"""An iCalendar (.ics) file for a dinner (#22): the three courses and the after-party.

Only what the public dinner page already shows: times, the course names and the after-party's
name. Never an address, because hosts' addresses are revealed on the night (and the after-party
address stays on the dinner page). Plain text in the RFC 5545 format, no extra dependency.
"""

from datetime import datetime, timedelta, timezone as dt_timezone

from django.utils import timezone

PRODID = "-//Running Dinner New Haven//EN"
COURSE_LABELS = (("starter", "Starter"), ("main", "Main course"), ("dessert", "Dessert"))
AFTER_PARTY_HOURS = 2  # the after-party starts when dessert ends and is planned for two hours


def _start(dinner, field):
    return timezone.make_aware(datetime.combine(dinner.date, getattr(dinner, field)))


def _utc(moment):
    return moment.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _escape(text):
    """Escape text values as RFC 5545 requires: backslash, semicolon, comma and line breaks."""
    return (
        str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
        .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
    )


def _fold(line):
    """Lines are at most 75 bytes; continuation lines start with one space. Never splits a character."""
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line
    parts, current, size = [], "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        limit = 75 if not parts else 74  # a continuation line spends one byte on its leading space
        if size + width > limit:
            parts.append(current)
            current, size = "", 0
        current += char
        size += width
    parts.append(current)
    return "\r\n ".join(parts)


def course_windows(dinner):
    """[(label, start, end)] for the three courses: each lasts until the next one starts.

    Dessert lasts as long as the gap between main and dessert, so the courses are evenly spaced.
    """
    starts = [_start(dinner, f"{key}_time") for key, _label in COURSE_LABELS]
    ends = [starts[1], starts[2], starts[2] + (starts[2] - starts[1])]
    return [(label, start, end) for (_key, label), start, end in zip(COURSE_LABELS, starts, ends)]


def build_ics(dinner, now=None):
    stamp = _utc(now or timezone.now())
    windows = course_windows(dinner)
    after_start = windows[-1][2]
    events = [
        (f"course-{key}", f"{dinner.title}: {label}", start, end, dinner.theme)
        for (key, _), (label, start, end) in zip(COURSE_LABELS, windows)
    ]
    events.append(
        (
            "after-party",
            f"{dinner.title}: After-party at {dinner.after_party_name}",
            after_start,
            after_start + timedelta(hours=AFTER_PARTY_HOURS),
            "Where we all meet after dessert.",
        )
    )
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    for uid, summary, start, end, description in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:dinner-{dinner.pk}-{uid}@running-dinner",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_utc(start)}",
            f"DTEND:{_utc(end)}",
            f"SUMMARY:{_escape(summary)}",
            f"DESCRIPTION:{_escape(description)}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
