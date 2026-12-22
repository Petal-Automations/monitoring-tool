"""Celery application. Run one beat, and a worker for each queue, as separate processes."""

from pathlib import Path
from typing import Any

from celery import Celery
from celery.signals import heartbeat_sent, setup_logging, worker_ready
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.core.error_tracking import start_error_tracking
from app.core.logging import configure_logging
from app.core.storage import StorageError

# For jobs that somebody waits for: the database or the storage is back after some minutes.
RETRY_WHEN_UNAVAILABLE: dict[str, Any] = {
    "autoretry_for": (OperationalError, *StorageError),
    "retry_backoff": 5,
    "max_retries": 6,
}

celery_app = Celery(
    "workpulse",
    include=[
        "app.ai.tasks",
        "app.billing.tasks",
        "app.notifications.checks",
        "app.notifications.outbox",
        "app.notifications.tasks",
        "app.reports.schedules",
        "app.reports.tasks",
        "app.worker.erasure",
        "app.worker.maintenance",
        "app.worker.runs",
    ],
)
celery_app.conf.update(
    broker_url=get_settings().broker_url,
    task_ignore_result=True,
    task_serializer="json",
    accept_content=["json"],
    enable_utc=True,
    # A job is acknowledged after it finishes, so a crashed worker does not lose it.
    task_acks_late=True,
    # Long reports and slow AI providers have their own workers, so that they do not hold up
    # emails and deletions.
    task_default_queue="default",
    task_routes={"reports.*": {"queue": "reports"}, "ai.*": {"queue": "ai"}},
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=300,
    task_soft_time_limit=240,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600, "socket_timeout": 5},
    beat_schedule={
        "purge-expired-credentials": {
            "task": "maintenance.purge_expired_credentials",
            "schedule": 3600.0,
        },
        "purge-screenshots": {
            "task": "maintenance.purge_screenshots",
            "schedule": 900.0,
        },
        "reconcile-billing": {
            "task": "billing.reconcile",
            "schedule": 600.0,
        },
        "record-usage": {
            "task": "billing.record_usage",
            "schedule": 3600.0,
        },
        "send-notifications": {
            "task": "notifications.send_waiting",
            "schedule": 60.0,
        },
        "check-notifications": {
            "task": "notifications.check",
            "schedule": 900.0,
        },
        "attendance-summaries": {
            "task": "notifications.attendance",
            "schedule": 900.0,
        },
        "run-schedules": {
            "task": "schedules.run",
            "schedule": 300.0,
        },
        "purge-recorded-data": {
            "task": "maintenance.purge_recorded_data",
            "schedule": 3600.0,
        },
        "erase": {
            "task": "maintenance.erase",
            "schedule": 3600.0,
        },
        "purge-notifications": {
            "task": "maintenance.purge_notifications",
            "schedule": 21600.0,
        },
        "purge-insights": {
            "task": "maintenance.purge_insights",
            "schedule": 900.0,
        },
        "purge-reports": {
            "task": "maintenance.purge_reports",
            "schedule": 900.0,
        },
    },
)


@setup_logging.connect
def _configure_logging(**_: Any) -> None:
    configure_logging(get_settings().log_level)
    start_error_tracking("worker")


# A worker that still talks to the queue touches this file, and Kubernetes looks at its age. Asking
# the worker itself would start a whole Python program every time.
ALIVE = Path("/tmp/alive")  # noqa: S108


@worker_ready.connect
@heartbeat_sent.connect
def _alive(**_: Any) -> None:
    ALIVE.touch()
