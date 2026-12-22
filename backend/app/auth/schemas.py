import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.organizations.permissions import Permission
from app.organizations.schemas import OrgName, TimeZone

_COMMON = ("password", "123456", "qwerty", "letmein", "welcome", "workpulse")


def _reject_common(value: str) -> str:
    remainder = value.lower()
    for word in _COMMON:
        remainder = remainder.replace(word, "")
    if len(remainder) < 6 or len(set(value)) < 5:
        raise ValueError("is too easy to guess")
    return value


Email = Annotated[EmailStr, Field(max_length=254), AfterValidator(str.lower)]
NewPassword = Annotated[str, Field(min_length=12, max_length=128), AfterValidator(_reject_common)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=40)]
Token = Annotated[str, Field(min_length=20, max_length=200)]


class RegisterIn(BaseModel):
    full_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)
    ]
    email: Email
    password: NewPassword
    organization_name: OrgName
    timezone: TimeZone = "UTC"

    @model_validator(mode="after")
    def _password_differs_from_email(self) -> Self:
        if self.email.split("@")[0] in self.password.lower():
            raise ValueError("The password must not contain your email name")
        return self


class LoginIn(BaseModel):
    email: Email
    password: Annotated[str, Field(min_length=1, max_length=128)]
    # From the authenticator app, or a recovery code. Only for accounts with a second step.
    code: Code | None = None


class EmailIn(BaseModel):
    email: Email


class TokenIn(BaseModel):
    token: Token


class ResetPasswordIn(BaseModel):
    token: Token
    password: NewPassword


class ChangePasswordIn(BaseModel):
    current_password: Annotated[str, Field(min_length=1, max_length=128)]
    new_password: NewPassword


class PasswordIn(BaseModel):
    password: Annotated[str, Field(min_length=1, max_length=128)]


class DeleteAccountIn(PasswordIn):
    code: Code | None = None


class CodeIn(BaseModel):
    code: Code


class PasswordAndCodeIn(PasswordIn, CodeIn):
    pass


class SecondFactorOut(BaseModel):
    enabled_at: datetime | None
    recovery_codes_left: int


class SecondFactorSetupOut(BaseModel):
    """Shown once. The address is what the app reads from the picture."""

    secret: str
    address: str


class RecoveryCodesOut(BaseModel):
    recovery_codes: list[str]


class MessageOut(BaseModel):
    message: str


class AccessTokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105  # the OAuth token type
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    organization_status: str
    role_key: str
    role_name: str
    permissions: list[Permission]
    # Set when this person's own work is recorded in the organization.
    employee_id: uuid.UUID | None
    # Set for staff of the platform who may look in until then.
    support_until: datetime | None = None


class MeOut(BaseModel):
    user: UserOut
    is_platform_admin: bool
    # Whether this session was opened with a second step.
    second_factor: bool
    memberships: list[MembershipOut]


class SessionOut(BaseModel):
    id: uuid.UUID
    ip_address: str | None
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
    is_current: bool
