from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.attendance.calculation import Span, Totals, day_start, shift_on, summarize, working_day

KOLKATA = ZoneInfo("Asia/Kolkata")
BERLIN = ZoneInfo("Europe/Berlin")
WEEKDAYS = {d: (time(9), time(18)) for d in range(5)}
NIGHTS = {d: (time(22), time(6)) for d in range(5)}
ROUND_THE_CLOCK = {d: (time(8), time(8)) for d in range(7)}
MONDAY = date(2026, 12, 21)
DAY = timedelta(days=1)


def at(day: date, clock: str, zone: ZoneInfo = KOLKATA) -> datetime:
    return datetime.combine(day, time.fromisoformat(clock), zone).astimezone(UTC)


@pytest.mark.parametrize(
    ("hours", "day", "clock", "expected"),
    [
        (WEEKDAYS, MONDAY, "09:00", MONDAY),
        (WEEKDAYS, MONDAY, "05:00", MONDAY),
        # Working late on Monday is still Monday, until four hours before Tuesday's shift.
        (WEEKDAYS, MONDAY + DAY, "02:00", MONDAY),
        (WEEKDAYS, MONDAY + DAY, "05:01", MONDAY + DAY),
        # Friday's evening ends at midnight, because Saturday has no shift.
        (WEEKDAYS, MONDAY + 5 * DAY, "00:30", MONDAY + 5 * DAY),
        # A night shift is one day.
        (NIGHTS, MONDAY, "22:00", MONDAY),
        (NIGHTS, MONDAY + DAY, "05:59", MONDAY),
        (NIGHTS, MONDAY + DAY, "17:59", MONDAY),
        (NIGHTS, MONDAY + DAY, "18:00", MONDAY + DAY),
        # Friday's night shift ends on Saturday at 06:00, plus the margin.
        (NIGHTS, MONDAY + 5 * DAY, "09:59", MONDAY + 4 * DAY),
        (NIGHTS, MONDAY + 5 * DAY, "10:00", MONDAY + 5 * DAY),
        (ROUND_THE_CLOCK, MONDAY + DAY, "07:59", MONDAY),
        (ROUND_THE_CLOCK, MONDAY + DAY, "08:00", MONDAY + DAY),
        ({}, MONDAY, "00:00", MONDAY),
        ({}, MONDAY, "23:59", MONDAY),
    ],
)
def test_working_day(
    hours: dict[int, tuple[time, time]], day: date, clock: str, expected: date
) -> None:
    assert working_day(at(day, clock), hours, KOLKATA) == expected


@pytest.mark.parametrize("hours", [WEEKDAYS, NIGHTS, ROUND_THE_CLOCK, {}])
def test_every_moment_belongs_to_exactly_one_day(hours: dict[int, tuple[time, time]]) -> None:
    """Across both clock changes of a year, days follow each other without gaps or overlap."""
    for first in (date(2026, 3, 26), date(2026, 10, 22)):
        starts = [day_start(first + i * DAY, hours, BERLIN) for i in range(9)]
        assert starts == sorted(set(starts))
        moment = starts[0]
        while moment < starts[-1]:
            day = working_day(moment, hours, BERLIN)
            assert day_start(day, hours, BERLIN) <= moment < day_start(day + DAY, hours, BERLIN)
            moment += timedelta(minutes=15)


def test_shift_over_a_clock_change_has_its_real_length() -> None:
    nights = {5: (time(22), time(6))}
    shift = shift_on(date(2026, 10, 24), nights, BERLIN)  # one hour is repeated that night
    assert shift
    assert shift[1] - shift[0] == timedelta(hours=9)


def span(kind: str, start: str, end: str) -> Span:
    return Span(kind, at(MONDAY, start), at(MONDAY, end))


def total(*spans: Span) -> Totals | None:
    return summarize(spans, at(MONDAY, "00:00"), at(MONDAY + DAY, "00:00"))


def test_a_day_with_break_idle_time_and_a_gap() -> None:
    result = total(
        span("active", "09:00", "11:00"),
        span("idle", "11:00", "11:20"),
        span("active", "11:20", "13:00"),
        span("break", "13:00", "14:00"),
        # Nothing was reported from 14:00 to 15:00, so that hour is attendance and nothing else.
        span("active", "15:00", "18:00"),
    )
    assert result == Totals(
        at(MONDAY, "09:00"), at(MONDAY, "18:00"), active=24000, idle=1200, on_break=3600
    )


def test_two_computers_do_not_double_the_time() -> None:
    result = total(
        span("active", "09:00", "12:00"),
        span("idle", "09:00", "10:00"),
        span("active", "10:00", "11:00"),
        span("break", "11:30", "12:30"),
    )
    assert result
    assert (result.active, result.idle, result.on_break) == (9000, 0, 3600)


def test_idle_time_at_the_edges_is_not_attendance() -> None:
    assert total(span("idle", "07:00", "23:00")) is None
    assert total() is None
    result = total(
        span("idle", "07:00", "09:00"),
        span("active", "09:00", "10:00"),
        span("idle", "10:00", "23:00"),
    )
    assert result == Totals(at(MONDAY, "09:00"), at(MONDAY, "10:00"), 3600, 0, 0)


def test_spans_are_cut_at_the_edges_of_the_day() -> None:
    whole = Span("active", at(MONDAY - DAY, "23:00"), at(MONDAY, "01:00"))
    result = total(whole)
    assert result
    assert (result.first_in, result.active) == (at(MONDAY, "00:00"), 3600)
