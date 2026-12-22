import uuid

from app.analytics.models import Rating, UsageCategory

# A start that each organization can change. Nothing is in a category until someone puts it there.
STANDARD: tuple[tuple[str, Rating], ...] = (
    ("Work-related", Rating.WORK),
    ("Communication", Rating.WORK),
    ("Development", Rating.WORK),
    ("Design", Rating.WORK),
    ("Administration", Rating.WORK),
    ("Entertainment", Rating.OTHER),
    ("Restricted", Rating.OTHER),
)


def standard_categories(org_id: uuid.UUID) -> list[UsageCategory]:
    return [UsageCategory(organization_id=org_id, name=n, rating=r) for n, r in STANDARD]
