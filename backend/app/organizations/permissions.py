"""Permission catalogue and the roles every new organization starts with.

Only permissions that an endpoint enforces today are listed. A phase that adds a permission also
adds a migration that grants it to the built-in roles of existing organizations.
"""

from dataclasses import dataclass
from enum import StrEnum


class Permission(StrEnum):
    ORGANIZATION_READ = "organization.read"
    ORGANIZATION_UPDATE = "organization.update"
    MEMBERS_READ = "members.read"
    MEMBERS_MANAGE = "members.manage"
    ROLES_READ = "roles.read"
    ROLES_MANAGE = "roles.manage"
    AUDIT_READ = "audit.read"
    MEMBERS_INVITE = "members.invite"
    EMPLOYEES_READ = "employees.read"
    EMPLOYEES_READ_ALL = "employees.read_all"
    EMPLOYEES_MANAGE = "employees.manage"
    STRUCTURE_MANAGE = "structure.manage"
    DEVICES_READ = "devices.read"
    DEVICES_MANAGE = "devices.manage"
    POLICIES_READ = "policies.read"
    POLICIES_MANAGE = "policies.manage"
    ATTENDANCE_READ = "attendance.read"
    ATTENDANCE_MANAGE = "attendance.manage"
    ACTIVITY_READ = "activity.read"
    SCREENSHOTS_READ = "screenshots.read"
    SCREENSHOTS_DELETE = "screenshots.delete"
    REPORTS_CREATE = "reports.create"
    CATEGORIES_MANAGE = "categories.manage"
    AI_USE = "ai.use"
    AI_MANAGE = "ai.manage"
    BILLING_READ = "billing.read"
    BILLING_MANAGE = "billing.manage"
    SUPPORT_MANAGE = "support.manage"


PERMISSION_DESCRIPTIONS: dict[Permission, str] = {
    Permission.ORGANIZATION_READ: "View the organization profile and settings",
    Permission.ORGANIZATION_UPDATE: "Change the organization profile and settings",
    Permission.MEMBERS_READ: "View members and their roles",
    Permission.MEMBERS_MANAGE: "Change member roles and remove members",
    Permission.ROLES_READ: "View roles and their permissions",
    Permission.ROLES_MANAGE: "Create roles and change their permissions",
    Permission.AUDIT_READ: "View the audit log",
    Permission.MEMBERS_INVITE: "Invite employees to sign in",
    Permission.EMPLOYEES_READ: "View employees in the teams they lead",
    Permission.EMPLOYEES_READ_ALL: "View employees in every team",
    Permission.EMPLOYEES_MANAGE: "Add, change and deactivate employees",
    Permission.STRUCTURE_MANAGE: "Manage departments, teams, locations, schedules and holidays",
    Permission.DEVICES_READ: "View the computers of employees they can see",
    Permission.DEVICES_MANAGE: "Link and revoke the computers of employees they can see",
    Permission.POLICIES_READ: "View monitoring policies",
    Permission.POLICIES_MANAGE: "Decide what is recorded, and about whom",
    Permission.ATTENDANCE_READ: "View the attendance and leave of employees they can see",
    Permission.ATTENDANCE_MANAGE: "Correct attendance and enter leave",
    Permission.ACTIVITY_READ: "View activity, programs and websites of employees they can see",
    Permission.SCREENSHOTS_READ: "View screenshots of employees they can see. Each view is logged",
    Permission.SCREENSHOTS_DELETE: "Delete screenshots of employees they can see",
    Permission.REPORTS_CREATE: "Make and download reports from the data they can see",
    Permission.CATEGORIES_MANAGE: "Decide which programs and websites count as work",
    Permission.AI_USE: "Ask the AI about the data they can see",
    Permission.AI_MANAGE: "Decide whether numbers are sent to an AI provider",
    Permission.BILLING_READ: "View the subscription, its usage and invoices",
    Permission.BILLING_MANAGE: "Choose the plan, pay for it and cancel it",
    Permission.SUPPORT_MANAGE: "Decide whether WorkPulse staff may look in for a limited time",
}

ALL_PERMISSIONS = frozenset(Permission)
OWNER_ROLE = "owner"
EMPLOYEE_ROLE = "employee"


@dataclass(frozen=True)
class RoleTemplate:
    key: str
    name: str
    permissions: frozenset[Permission]


# What staff of the platform can see during a support access: how things are set up, and nothing
# about the work of employees.
SUPPORT_PERMISSIONS = frozenset(
    {
        Permission.ORGANIZATION_READ,
        Permission.MEMBERS_READ,
        Permission.ROLES_READ,
        Permission.EMPLOYEES_READ,
        Permission.EMPLOYEES_READ_ALL,
        Permission.DEVICES_READ,
        Permission.POLICIES_READ,
        Permission.BILLING_READ,
    }
)

_TEAM_ACCESS = frozenset(
    {
        Permission.ORGANIZATION_READ,
        Permission.EMPLOYEES_READ,
        Permission.DEVICES_READ,
        Permission.ATTENDANCE_READ,
        Permission.ACTIVITY_READ,
        Permission.REPORTS_CREATE,
        Permission.AI_USE,
    }
)

DEFAULT_ROLES = (
    RoleTemplate(OWNER_ROLE, "Organization Owner", ALL_PERMISSIONS),
    RoleTemplate("admin", "Organization Admin", ALL_PERMISSIONS),
    RoleTemplate(
        "hr_manager",
        "HR Manager",
        _TEAM_ACCESS
        | {
            Permission.MEMBERS_READ,
            Permission.ROLES_READ,
            Permission.MEMBERS_INVITE,
            Permission.EMPLOYEES_READ_ALL,
            Permission.EMPLOYEES_MANAGE,
            Permission.STRUCTURE_MANAGE,
            Permission.DEVICES_MANAGE,
            Permission.POLICIES_READ,
            Permission.ATTENDANCE_MANAGE,
        },
    ),
    # These two see only the teams they lead.
    RoleTemplate("team_manager", "Team Manager", _TEAM_ACCESS),
    RoleTemplate("supervisor", "Supervisor", _TEAM_ACCESS),
    RoleTemplate(EMPLOYEE_ROLE, "Employee", frozenset({Permission.ORGANIZATION_READ})),
)
