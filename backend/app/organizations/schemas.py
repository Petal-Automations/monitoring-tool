import uuid
from datetime import datetime
from typing import Annotated
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.organizations.permissions import Permission

_ZONES = frozenset(available_timezones())


def _known_zone(value: str) -> str:
    if value not in _ZONES:
        raise ValueError("must be an IANA time zone, such as Asia/Kolkata")
    return value


OrgName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
RoleName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
KeepDays = Annotated[int, Field(ge=30, le=3650)]
TimeZone = Annotated[str, AfterValidator(_known_zone)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class _Patch(BaseModel):
    """A partial update: unknown fields are refused rather than ignored."""

    model_config = ConfigDict(extra="forbid")


class OrganizationCreate(BaseModel):
    name: OrgName
    timezone: TimeZone = "UTC"


class OrganizationPatch(_Patch):
    name: OrgName


class OrganizationOut(_Out):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    created_at: datetime
    delete_at: datetime | None


class SettingsOut(_Out):
    timezone: str
    week_start: int
    privacy_contact_email: str | None
    activity_keep_days: int | None
    attendance_keep_days: int | None
    delete_from: datetime | None
    updated_at: datetime


class SettingsPatch(_Patch):
    timezone: TimeZone | None = None
    week_start: Annotated[int, Field(ge=0, le=6)] | None = None
    privacy_contact_email: EmailStr | None = None
    # Empty means that nothing is deleted by time.
    activity_keep_days: KeepDays | None = None
    attendance_keep_days: KeepDays | None = None


class DeletionIn(BaseModel):
    name: str
    password: Annotated[str, Field(min_length=1, max_length=128)]


class RoleOut(BaseModel):
    id: uuid.UUID
    key: str
    name: str
    is_system: bool
    permissions: list[Permission]
    member_count: int


class RoleCreate(BaseModel):
    name: RoleName
    permissions: set[Permission]


class RolePatch(_Patch):
    name: RoleName | None = None
    permissions: set[Permission] | None = None


class PermissionOut(BaseModel):
    key: Permission
    description: str


class MemberOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    role_id: uuid.UUID
    role_name: str
    is_owner: bool
    joined_at: datetime


class MemberPatch(_Patch):
    role_id: uuid.UUID
