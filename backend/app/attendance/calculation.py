"""How a working day is calculated. Pure functions, so that every rule can be tested by itself.

A working day belongs to the date on which its shift starts. It begins four hours before the shift
and lasts until the next working day begins, so a night shift is one day and not two halves. On a
day without a shift it begins at midnight, or four hours after the previous shift has ended.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MARGIN = timedelta(hours=4)
DAY = timedelta(days=1)

# When two computers, or a break and an idle computer, overlap, the first kind here counts.
PRIORITY = ("break", "active", "idle")

type Hours = Mapping[int, tuple[time, time]]  # weekday to start and end, in local time


@dataclass(frozen=True)
class Span:
    kind: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Totals:
    first_in: datetime
    last_out: datetime
    active: int
    idle: int
    on_break: int


def shift_on(day: date, hours: Hours, zone: ZoneInfo) -> tuple[datetime, datetime] | None:
    """Start and end of the shift that starts on ``day``, in UTC."""
    if day.weekday() not in hours:
        return None
    start, end = hours[day.weekday()]
    last = day if end > start else day + DAY
    # Local times are attached first and converted then, so a clock change in the night is right.
    return (
        datetime.combine(day, start, zone).astimezone(UTC),
        datetime.combine(last, end, zone).astimezone(UTC),
    )


def day_start(day: date, hours: Hours, zone: ZoneInfo) -> datetime:
    shift = shift_on(day, hours, zone)
    previous = shift_on(day - DAY, hours, zone)
    if shift:
        begin = shift[0] - MARGIN
        return max(begin, min(previous[1], shift[0])) if previous else begin
    midnight = datetime.combine(day, time(), zone).astimezone(UTC)
    return max(midnight, previous[1] + MARGIN) if previous else midnight


def working_day(moment: datetime, hours: Hours, zone: ZoneInfo) -> date:
    """The date of the working day that contains ``moment``."""
    local = moment.astimezone(zone).date()
    for day in (local + DAY, local, local - DAY):
        if day_start(day, hours, zone) <= moment:
            return day
    return local - DAY


def summarize(spans: Iterable[Span], begin: datetime, end: datetime) -> Totals | None:
    """Add up each kind of time between two moments. Overlapping spans count once."""
    clipped = [
        Span(s.kind, max(s.start, begin), min(s.end, end))
        for s in spans
        if s.start < end and s.end > begin
    ]
    present = [s for s in clipped if s.kind != "idle"]
    if not present:
        return None  # a computer that nobody used is not attendance
    first_in = min(s.start for s in present)
    last_out = max(s.end for s in present)

    changes = sorted(
        change for s in clipped for change in ((s.start, s.kind, 1), (s.end, s.kind, -1))
    )
    seconds = dict.fromkeys(PRIORITY, 0.0)
    open_spans = dict.fromkeys(PRIORITY, 0)
    previous = first_in
    for moment, kind, step in changes:
        upto = min(max(moment, first_in), last_out)
        current = next((k for k in PRIORITY if open_spans[k]), None)
        if current:
            seconds[current] += (upto - previous).total_seconds()
        previous = upto
        open_spans[kind] += step
    return Totals(
        first_in,
        last_out,
        round(seconds["active"]),
        round(seconds["idle"]),
        round(seconds["break"]),
    )
