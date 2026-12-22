from datetime import UTC, datetime, timedelta

import pytest

from app.analytics.calculation import Used, UsedTime, rule_for, usage_of_day

BEGIN = datetime(2026, 12, 21, tzinfo=UTC)
END = BEGIN + timedelta(days=1)


def used(kind: str, name: str, start: float, end: float) -> Used:
    """Minutes after nine."""
    nine = BEGIN + timedelta(hours=9)
    return Used(kind, name, nine + timedelta(minutes=start), nine + timedelta(minutes=end))


def test_adds_up_and_counts_two_computers_once() -> None:
    spans = [
        used("application", "Excel", 0, 10),
        used("application", "Excel", 5, 15),
        used("application", "Excel", 30, 40),
        used("application", "Word", 15, 20),
    ]
    assert usage_of_day(spans, BEGIN, END) == [
        UsedTime("application", "Excel", 25 * 60, 0),
        UsedTime("application", "Word", 5 * 60, 0),
    ]


def test_browser_time_counts_for_the_website() -> None:
    spans = [
        used("application", "Chrome", 0, 30),
        used("website", "a.example", 0, 10),
        used("website", "b.example", 10, 25),
    ]
    result = {row.name: row for row in usage_of_day(spans, BEGIN, END)}
    assert result["Chrome"] == UsedTime("application", "Chrome", 1800, 1500)
    # So each minute is in exactly one category.
    assert sum(row.seconds - row.browsing for row in result.values()) == 1800


def test_a_day_takes_only_its_part() -> None:
    spans = [
        Used("application", "Excel", BEGIN - timedelta(minutes=5), BEGIN + timedelta(minutes=5)),
        Used("application", "Word", END, END + timedelta(minutes=5)),
    ]
    assert usage_of_day(spans, BEGIN, END) == [UsedTime("application", "Excel", 300, 0)]


RULES = {
    ("website", "example.com"): "work",
    ("website", "play.example.com"): "fun",
    ("application", "excel"): "work",
}


@pytest.mark.parametrize(
    ("kind", "name", "expected"),
    [
        ("website", "example.com", "work"),
        ("website", "mail.example.com", "work"),
        ("website", "play.example.com", "fun"),
        ("website", "eu.play.example.com", "fun"),
        ("website", "notexample.com", None),
        ("website", "com", None),
        ("application", "Excel", "work"),
        ("application", "Excel Viewer", None),
        ("application", "example.com", None),
    ],
)
def test_the_closest_rule_wins(kind: str, name: str, expected: str | None) -> None:
    assert rule_for(kind, name, RULES) == expected
