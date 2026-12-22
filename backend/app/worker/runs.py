"""Remember when each regular job last worked, so that one that stopped is noticed."""

import time
from datetime import UTC, datetime
from typing import Any

from celery.signals import task_failure, task_postrun, task_prerun
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.admin.models import JobRun
from app.core.db import worker_session
from app.core.logging import get_logger
from app.worker.celery_app import celery_app

log = get_logger(__name__)
_started: dict[str, float] = {}


def regular_jobs() -> dict[str, int]:
    """Name and seconds between two runs."""
    schedule = celery_app.conf.beat_schedule.values()
    return {entry["task"]: int(entry["schedule"]) for entry in schedule}


def _save(name: str, **values: Any) -> None:
    now = datetime.now(UTC)
    try:
        with worker_session() as db:
            query = insert(JobRun).values(name=name, **{"started_at": now, **values})
            db.execute(query.on_conflict_do_update(index_elements=["name"], set_=values))
    except SQLAlchemyError as error:
        # The job itself matters more than the note about it.
        log.error("job_run_not_saved", job=name, exc_info=error)


@task_prerun.connect
def _begin(task_id: str, task: Any, **_: Any) -> None:
    if task.name in regular_jobs():
        _started[task_id] = time.monotonic()
        _save(task.name, started_at=datetime.now(UTC))


@task_postrun.connect
def _end(task_id: str, task: Any, state: str | None = None, **_: Any) -> None:
    begun = _started.pop(task_id, None)
    if begun is not None and state == "SUCCESS":
        _save(
            task.name,
            succeeded_at=datetime.now(UTC),
            error=None,
            seconds=round(time.monotonic() - begun, 3),
        )


@task_failure.connect
def _fail(sender: Any, exception: BaseException, **_: Any) -> None:
    if sender.name in regular_jobs():
        # Only the kind of error. Its text could contain data.
        _save(sender.name, failed_at=datetime.now(UTC), error=type(exception).__name__)
