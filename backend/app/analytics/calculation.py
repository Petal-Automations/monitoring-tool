"""How usage and attendance become numbers. Pure functions, so that every rule can be tested alone.

docs/ANALYTICS.md explains the same rules to people.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from datetime import datetime

from app.attendance.schemas import AttendanceDay

type Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class Used:
    kind: str
    name: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class UsedTime:
    kind: str
    name: str
    seconds: int
    browsing: int


def union(intervals: Iterable[Interval]) -> list[Interval]:
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def seconds(intervals: Iterable[Interval]) -> float:
    return sum((end - start).total_seconds() for start, end in intervals)


def overlap(first: list[Interval], second: list[Interval]) -> float:
    """The time that two merged lists have in common."""
    total, i, j = 0.0, 0, 0
    while i < len(first) and j < len(second):
        start, end = max(first[i][0], second[j][0]), min(first[i][1], second[j][1])
        total += max((end - start).total_seconds(), 0)
        if first[i][1] <= second[j][1]:
            i += 1
        else:
            j += 1
    return total


def usage_of_day(spans: Iterable[Used], begin: datetime, end: datetime) -> list[UsedTime]:
    """Add up each program and website of one working day. Two computers count once."""
    grouped: dict[tuple[str, str], list[Interval]] = defaultdict(list)
    for span in spans:
        if span.start < end and span.end > begin:
            grouped[span.kind, span.name].append((max(span.start, begin), min(span.end, end)))
    merged = {key: union(value) for key, value in grouped.items()}
    websites = union(i for (kind, _), value in merged.items() if kind == "website" for i in value)
    result = []
    for (kind, name), value in sorted(merged.items()):
        total = round(seconds(value))
        browsing = round(overlap(value, websites)) if kind == "application" else 0
        if total:
            result.append(UsedTime(kind, name, total, min(browsing, total)))
    return result


def rule_for[T](kind: str, name: str, rules: Mapping[tuple[str, str], T]) -> T | None:
    """A program needs its exact name. For a website, the longest matching domain wins."""
    name = name.lower()
    if kind == "application":
        return rules.get((kind, name))
    labels = name.split(".")
    for i in range(len(labels)):
        if found := rules.get((kind, ".".join(labels[i:]))):
            return found
    return None


@dataclass
class Metrics:
    """Totals over people and days. ``*_days`` count one for each person and day."""

    present_days: int = 0
    absent_days: int = 0
    leave_days: int = 0
    late_days: int = 0
    attendance_seconds: int = 0
    active_seconds: int = 0
    idle_seconds: int = 0
    break_seconds: int = 0
    worked_seconds: int = 0
    planned_seconds: int = 0
    overtime_seconds: int = 0

    def add(self, day: AttendanceDay) -> None:
        self.present_days += day.status == "present"
        self.absent_days += day.status == "absent"
        self.leave_days += day.status == "leave"
        self.late_days += day.late_seconds > 0
        for name in _SECONDS:
            setattr(self, name, getattr(self, name) + getattr(day, name))

    def merge(self, other: "Metrics") -> None:
        for field in fields(self):
            setattr(self, field.name, getattr(self, field.name) + getattr(other, field.name))


_SECONDS = [f.name for f in fields(Metrics) if f.name.endswith("_seconds")]
