"""Imports every model module, so that Alembic and the mapper see the full schema."""

from app.ai.models import AiInsight, AiSettings, AiUsage
from app.analytics.models import CategoryRule, DailyUsage, UsageCategory
from app.attendance.models import AttendanceAdjustment, AttendanceRecord, LeaveRecord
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
from app.monitoring.models import ActivitySpan, MonitoringPolicy, PolicyAssignment, UsageSpan
from app.organizations.models import (
    Organization,
    OrganizationMembership,
    OrganizationSettings,
    Role,
)
from app.reports.models import ReportJob
from app.screenshots.models import Screenshot, ScreenshotView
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
    "ActivitySpan",
    "AiInsight",
    "AiSettings",
    "AiUsage",
    "AttendanceAdjustment",
    "AttendanceRecord",
    "AuditLog",
    "Base",
    "CategoryRule",
    "DailyUsage",
    "Department",
    "Device",
    "DeviceCredential",
    "DeviceEnrollment",
    "DeviceEvent",
    "DeviceStatusChange",
    "Employee",
    "EmployeeInvitation",
    "Holiday",
    "LeaveRecord",
    "Location",
    "MonitoringPolicy",
    "Organization",
    "OrganizationMembership",
    "OrganizationSettings",
    "PolicyAssignment",
    "RefreshToken",
    "ReportJob",
    "Role",
    "Screenshot",
    "ScreenshotView",
    "Team",
    "TeamLead",
    "UsageCategory",
    "UsageSpan",
    "User",
    "UserSession",
    "UserToken",
    "WorkSchedule",
    "WorkScheduleDay",
]
