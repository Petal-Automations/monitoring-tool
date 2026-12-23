"""Application settings, read from environment variables prefixed with ``WP_``."""

from enum import StrEnum
from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_LENGTH = 32


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WP_", env_file=".env", env_ignore_empty=True, extra="ignore"
    )

    environment: Environment = Environment.DEVELOPMENT
    log_level: str = "INFO"
    release: str = "dev"
    # Address (DSN) of a service that collects unexpected errors. See docs/MONITORING.md.
    error_tracking_url: SecretStr | None = None

    # The API and worker connect as an unprivileged role that is subject to row-level security.
    database_url: SecretStr
    database_pool_size: int = Field(default=10, ge=1)
    database_max_overflow: int = Field(default=10, ge=0)
    # Only the migration job needs the owning role.
    migration_database_url: SecretStr | None = None
    db_app_role: str = Field(default="workpulse_app", pattern=r"^[a-z_][a-z0-9_]*$")

    redis_url: SecretStr
    celery_broker_url: SecretStr | None = None

    # Origin that serves the web application. Used in email links and Origin checks.
    public_web_url: str
    # Origin that agents use, if it is a different one.
    agent_url: str | None = None
    # Extra browser origins allowed to call the API. Not needed for a same-origin deployment.
    cors_origins: list[str] = []

    jwt_secret: SecretStr = Field(min_length=MIN_SECRET_LENGTH)
    # Set to the old secret while rotating, then clear it after one access-token lifetime.
    jwt_previous_secret: SecretStr | None = None
    # Encrypts what the server has to read again, such as the keys of authenticator apps. While
    # rotating, keep the old key as the previous one for as long as it encrypts something.
    encryption_key: SecretStr | None = Field(default=None, min_length=MIN_SECRET_LENGTH)
    encryption_previous_key: SecretStr | None = Field(default=None, min_length=MIN_SECRET_LENGTH)
    access_token_minutes: int = Field(default=10, ge=1, le=60)
    refresh_token_days: int = Field(default=14, ge=1, le=90)
    session_max_days: int = Field(default=30, ge=1, le=180)
    email_verification_hours: int = Field(default=48, ge=1)
    password_reset_minutes: int = Field(default=30, ge=5)

    # Private object storage. Without keys, screenshots cannot be turned on.
    s3_endpoint_url: str | None = None
    # The address of the same storage for browsers and agents, if it is a different one.
    s3_public_url: str | None = None
    # The address of the same storage for agents, if theirs is yet another one.
    s3_agent_url: str | None = None
    s3_region: str = "us-east-1"
    s3_bucket: str = "workpulse-private"
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None

    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    email_from: str = "WorkPulse AI <no-reply@workpulse.invalid>"

    # AI is off for every organization until its own administrators turn it on as well.
    ai_provider: Literal["anthropic"] | None = None
    ai_api_key: SecretStr | None = None
    ai_model: str = "claude-opus-5-6"
    # Only for a gateway in front of the provider.
    ai_base_url: str | None = None
    # Read and written tokens that each organization can use in a calendar month.
    ai_tokens_per_month: int = Field(default=2_000_000, ge=0)

    # Without a payment provider, nothing is limited and nobody can pay. See docs/BILLING.md.
    billing_provider: Literal["razorpay"] | None = None
    billing_key_id: str | None = None
    billing_key_secret: SecretStr | None = None
    billing_webhook_secret: SecretStr | None = None
    # Only for the stand-in in tests.
    billing_base_url: str | None = None
    trial_days: int = Field(default=14, ge=0, le=365)

    @property
    def is_deployed(self) -> bool:
        return self.environment in (Environment.STAGING, Environment.PRODUCTION)

    @property
    def broker_url(self) -> str:
        return (self.celery_broker_url or self.redis_url).get_secret_value()

    @property
    def allowed_origins(self) -> set[str]:
        return {_origin(self.public_web_url), *(_origin(o) for o in self.cors_origins)}

    @model_validator(mode="after")
    def _refuse_unsafe_deployments(self) -> Self:
        """Fail at startup instead of running a deployed environment insecurely."""
        if (self.s3_access_key is None) != (self.s3_secret_key is None):
            raise ValueError("Set both WP_S3_ACCESS_KEY and WP_S3_SECRET_KEY, or neither")
        if self.ai_provider and not self.ai_api_key:
            raise ValueError("WP_AI_PROVIDER needs WP_AI_API_KEY")
        keys = (self.billing_key_id, self.billing_key_secret, self.billing_webhook_secret)
        if self.billing_provider and not all(keys):
            raise ValueError(
                "WP_BILLING_PROVIDER needs WP_BILLING_KEY_ID, WP_BILLING_KEY_SECRET and "
                "WP_BILLING_WEBHOOK_SECRET"
            )
        if "*" in self.cors_origins:
            raise ValueError("WP_CORS_ORIGINS must list explicit origins")
        if not self.is_deployed:
            return self
        insecure = [
            o for o in (self.public_web_url, *self.cors_origins) if urlsplit(o).scheme != "https"
        ]
        if insecure:
            raise ValueError("WP_PUBLIC_WEB_URL and WP_CORS_ORIGINS must use https when deployed")
        if any(
            (url or "https:").startswith("http:") for url in (self.agent_url, self.s3_agent_url)
        ):
            raise ValueError("WP_AGENT_URL and WP_S3_AGENT_URL must use https when deployed")
        if self.encryption_key is None:
            raise ValueError("WP_ENCRYPTION_KEY must be set when deployed")
        if "change-me" in self.jwt_secret.get_secret_value():
            raise ValueError("WP_JWT_SECRET still holds the example value")
        if (self.s3_public_url or self.s3_endpoint_url or "https:").startswith("http:"):
            raise ValueError("The address of the object storage for clients must use https")
        if (self.ai_base_url or "https:").startswith("http:"):
            raise ValueError("WP_AI_BASE_URL must use https when deployed")
        if self.billing_base_url:
            raise ValueError("WP_BILLING_BASE_URL is only for tests")
        if not self.smtp_starttls:
            raise ValueError("WP_SMTP_STARTTLS must be true when deployed")
        return self


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
