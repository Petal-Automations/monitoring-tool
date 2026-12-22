import uuid

from app.monitoring.models import MonitoringPolicy


def standard_policy(org_id: uuid.UUID) -> MonitoringPolicy:
    """The policy of a new organization. It records no activity until someone turns that on."""
    return MonitoringPolicy(organization_id=org_id, name="Standard", is_default=True)
