"""What a change of plan costs. Amounts are in the smallest unit of the currency."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.billing.models import Interval, PlanPrice, Subscription

# The average length, so that a day costs the same in February and in March.
LENGTH = {Interval.MONTH: timedelta(days=365.25 / 12), Interval.YEAR: timedelta(days=365.25)}
# Less than this is not worth a payment, and providers refuse it.
SMALLEST = 100


@dataclass(frozen=True)
class Quote:
    due_now: int
    # Each following month or year.
    recurring: int
    # The first regular charge. Without it, that charge is the one due now.
    starts_at: datetime | None
    # Whether the new plan works from the payment on, or from ``starts_at`` on.
    immediate: bool


def quote(
    price: PlanPrice, seats: int, current: tuple[Subscription, PlanPrice] | None, now: datetime
) -> Quote:
    """A more expensive plan starts at once, for the difference. A cheaper one starts later.

    Time that is already paid is never charged again and never lost: the regular charges of the
    new plan begin when it ends.
    """
    recurring = price.amount * seats
    paid_until = current[0].access_until if current else None
    if current is None or paid_until is None or paid_until <= now:
        return Quote(recurring, recurring, None, True)
    subscription, old = current
    left = paid_until - now
    before = old.amount * subscription.seats * (left / LENGTH[Interval(old.interval)])
    after = recurring * (left / LENGTH[Interval(price.interval)])
    difference = round(after - before)
    if difference < SMALLEST:
        return Quote(0, recurring, paid_until, False)
    return Quote(difference, recurring, paid_until, True)
