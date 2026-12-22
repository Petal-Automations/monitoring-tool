"""Imports every model module, so that Alembic and the mapper see the full schema."""

from app.audit.models import AuditLog
from app.auth.models import RefreshToken, User, UserSession, UserToken
from app.core.db import Base
from app.devices.models import (
    Device,
    DeviceCredential,
    DeviceEnrollment,
    DeviceEvent,
    DeviceStatusChange,
)
from app.employees.models import Employee, EmployeeInvitation
from app.organizations.models import (
    Organization,
    OrganizationMembership,
    OrganizationSettings,
    Role,
)
from app.structure.models import (
    Department,
    Holiday,
    Location,
    Team,
    TeamLead,
    WorkSchedule,
    WorkScheduleDay,
)

__all__ = [
    "AuditLog",
    "Base",
    "Department",
    "Device",
    "DeviceCredential",
    "DeviceEnrollment",
    "DeviceEvent",
    "DeviceStatusChange",
    "Employee",
    "EmployeeInvitation",
    "Holiday",
    "Location",
    "Organization",
    "OrganizationMembership",
    "OrganizationSettings",
    "RefreshToken",
    "Role",
    "Team",
    "TeamLead",
    "User",
    "UserSession",
    "UserToken",
    "WorkSchedule",
    "WorkScheduleDay",
]
