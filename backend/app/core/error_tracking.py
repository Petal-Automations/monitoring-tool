"""Optional: send unexpected errors to a service that speaks the protocol of Sentry.

It gets the kind of error and the place in the code. It does not get values: no request bodies,
headers, addresses, variables or texts of errors, because all of them can hold personal data.
"""

from typing import Any

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration

from app.core.config import get_settings


def without_data(event: Any, _: dict[str, Any]) -> Any:
    for exception in event.get("exception", {}).get("values", []):
        exception["value"] = ""
    for part in ("request", "user", "breadcrumbs", "extra", "logentry", "message", "server_name"):
        event.pop(part, None)
    return event


def start_error_tracking(program: str) -> None:
    settings = get_settings()
    if settings.error_tracking_url is None:
        return
    sentry_sdk.init(
        dsn=settings.error_tracking_url.get_secret_value(),
        release=settings.release,
        environment=settings.environment,
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {"request": {"mode": "off"}},
            "http_bodies": [],
            "url_query_params": {"mode": "off"},
            "database_query_data": False,
            "queues": False,
            "gen_ai": {"inputs": False, "outputs": False},
            "stack_frame_variables": False,
            "frame_context_lines": 0,
        },
        max_request_body_size="never",
        before_send=without_data,
        # A line in the log is not an error of its own, and its text would be removed anyway.
        integrations=[LoggingIntegration(event_level=None)],
    )
    sentry_sdk.set_tag("program", program)
