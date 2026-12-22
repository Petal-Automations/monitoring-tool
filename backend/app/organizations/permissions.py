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


PERMISSION_DESCRIPTIONS: dict[Permission, str] = {
    Permission.ORGANIZATION_READ: "View the organization profile and settings",
    Permission.ORGANIZATION_UPDATE: "Change the organization profile and settings",
    Permission.MEMBERS_READ: "View members and their roles",
    Permission.MEMBERS_MANAGE: "Change member roles and remove members",
    Permission.ROLES_READ: "View roles and their permissions",
    Permission.ROLES_MANAGE: "Create roles and change their permissions",
    Permission.AUDIT_READ: "View the audit log",
}

ALL_PERMISSIONS = frozenset(Permission)
OWNER_ROLE = "owner"


@dataclass(frozen=True)
class RoleTemplate:
    key: str
    name: str
    permissions: frozenset[Permission]


_READ_BASICS = frozenset({Permission.ORGANIZATION_READ, Permission.MEMBERS_READ})

DEFAULT_ROLES = (
    RoleTemplate(OWNER_ROLE, "Organization Owner", ALL_PERMISSIONS),
    RoleTemplate("admin", "Organization Admin", ALL_PERMISSIONS),
    RoleTemplate("hr_manager", "HR Manager", _READ_BASICS | {Permission.ROLES_READ}),
    RoleTemplate("team_manager", "Team Manager", _READ_BASICS),
    RoleTemplate("supervisor", "Supervisor", _READ_BASICS),
    RoleTemplate("employee", "Employee", frozenset({Permission.ORGANIZATION_READ})),
)
