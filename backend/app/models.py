"""Imports every model module, so that Alembic and the mapper see the full schema."""

from app.admin.models import AdminAction, JobRun, PlatformAdmin, SupportAccess
from app.ai.models import AiInsight, AiSettings, AiUsage
from app.analytics.models import CategoryRule, DailyUsage, UsageCategory
from app.attendance.models import AttendanceAdjustment, AttendanceRecord, LeaveRecord
from app.audit.models import AuditLog
from app.auth.models import RefreshToken, User, UserSession, UserToken
from app.billing.models import (
    Invoice,
    PlanPrice,
    ProviderPrice,
    Subscription,
    SubscriptionPlan,
    UsageRecord,
    WebhookEvent,
)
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
from app.notifications.models import Notification, NotificationSetting
from app.organizations.models import (
    Organization,
    OrganizationMembership,
    OrganizationSettings,
    Role,
)
from app.reports.models import ReportJob, ReportSchedule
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
    "AdminAction",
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
    "Invoice",
    "JobRun",
    "LeaveRecord",
    "Location",
    "MonitoringPolicy",
    "Notification",
    "NotificationSetting",
    "Organization",
    "OrganizationMembership",
    "OrganizationSettings",
    "PlanPrice",
    "PlatformAdmin",
    "PolicyAssignment",
    "ProviderPrice",
    "RefreshToken",
    "ReportJob",
    "ReportSchedule",
    "Role",
    "Screenshot",
    "ScreenshotView",
    "Subscription",
    "SubscriptionPlan",
    "SupportAccess",
    "Team",
    "TeamLead",
    "UsageCategory",
    "UsageRecord",
    "UsageSpan",
    "User",
    "UserSession",
    "UserToken",
    "WebhookEvent",
    "WorkSchedule",
    "WorkScheduleDay",
]
