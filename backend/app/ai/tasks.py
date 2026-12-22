import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from billiard.exceptions import SoftTimeLimitExceeded

from app.ai import service
from app.ai.answers import answer, catalogue, scope_for
from app.ai.checking import is_supported
from app.ai.facts import Facts, day_name, days_text, summary, visible_names
from app.ai.models import AiInsight, InsightStatus
from app.ai.prompts import PLAN, WRITE
from app.ai.provider import Provider, ProviderError, Tokens, get_provider
from app.ai.schemas import FactOut, Plan, Result, StatementOut, Text
from app.core.db import worker_session
from app.core.errors import ApiError
from app.core.logging import get_logger
from app.organizations.permissions import Permission
from app.reports.schemas import Filters
from app.worker.celery_app import RETRY_WHEN_UNAVAILABLE, celery_app
from app.worker.tenant import acting_for

log = get_logger(__name__)

SOFT_LIMIT = 600
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass
class Work:
    """What is known about a job so far. Tokens are paid for even if it fails later."""

    insight: AiInsight
    tokens: Tokens = field(default_factory=Tokens)
    model: str | None = None
    result: Result | None = None
    scope: str | None = None


def finish(
    org_id: uuid.UUID, insight_id: uuid.UUID, error: str | None, work: Work | None = None
) -> None:
    with worker_session(org_id) as db:
        if work and (work.tokens.input or work.tokens.output):
            service.add_usage(db, org_id, work.tokens)
        insight = db.get(AiInsight, insight_id)
        if insight is None:
            return
        insight.status = InsightStatus.FAILED if error else InsightStatus.READY
        insight.error, insight.finished_at = error, datetime.now(UTC)
        if work:
            insight.input_tokens, insight.output_tokens = work.tokens.input, work.tokens.output
            insight.model, insight.scope = work.model, work.scope
            insight.result = work.result.model_dump(mode="json") if work.result else None
        service.tell(db, insight)


@celery_app.task(
    name=service.INSIGHT_TASK,
    soft_time_limit=SOFT_LIMIT,
    time_limit=SOFT_LIMIT + 60,
    **RETRY_WHEN_UNAVAILABLE,
)
def make_insight(organization_id: str, insight_id: str) -> None:
    org_id, job_id = uuid.UUID(organization_id), uuid.UUID(insight_id)
    with worker_session(org_id) as db:
        insight = db.get(AiInsight, job_id)
        if insight is None or insight.status != InsightStatus.WAITING:
            # A running one is here again only if its worker crashed. Asking again would cost twice.
            if insight and insight.status == InsightStatus.RUNNING:
                insight.status, insight.error = InsightStatus.FAILED, "internal_error"
                insight.finished_at = datetime.now(UTC)
            return
        insight.status = InsightStatus.RUNNING
    work = Work(insight)
    try:
        asyncio.run(_make(work))
    except (ApiError, ProviderError) as error:
        if isinstance(error, ProviderError):
            work.tokens += error.tokens
        finish(org_id, job_id, error.code, work)
        return
    except SoftTimeLimitExceeded:
        finish(org_id, job_id, "took_too_long", work)
        return
    except Exception:
        finish(org_id, job_id, "internal_error", work)
        raise
    finish(org_id, job_id, None, work)
    log.info(
        "insight_made",
        kind=insight.kind,
        model=work.model,
        read=work.tokens.input,
        written=work.tokens.output,
        removed=work.result.removed if work.result else None,
    )


async def _make(work: Work) -> None:
    insight, now = work.insight, datetime.now(UTC)
    provider = get_provider()
    who = (insight.user_id, insight.organization_id, *service.NEEDED)
    if insight.question is None:
        async with acting_for(*who) as (db, tenant):
            settings = await service.assert_enabled(db, tenant)
            work.scope = await service.access_of(db, tenant)
            today, _ = await service.today_for(db, tenant, now)
            names = await visible_names(db, tenant)
            scope = Filters.model_validate(insight.filters).scope()
            facts = await summary(
                db,
                tenant,
                names,
                scope,
                now,
                today,
                share_usage_names=settings.share_usage_names,
            )
        # No connection to the database is held while the provider thinks.
        await _write(work, provider, facts, days_text(scope), None)
        return

    async with acting_for(*who) as (db, tenant):
        await service.assert_enabled(db, tenant)
        today, week_start = await service.today_for(db, tenant, now)
        names = await visible_names(db, tenant)
        known = await catalogue(db, tenant, today)
        sees_usage = Permission.ACTIVITY_READ in tenant.permissions
    question = names.conceal(insight.question)
    planned = await provider.ask(
        PLAN,
        f"<today>{day_name(today)}, {today}</today>\n"
        f"<first_day_of_week>{WEEKDAYS[week_start]}</first_day_of_week>\n"
        f"<programs_and_websites>{'available' if sees_usage else 'not recorded'}"
        f"</programs_and_websites>\n{known.text()}\n<question>{question}</question>",
        Plan,
    )
    work.tokens += planned.tokens
    work.model = planned.model
    plan = planned.output
    if plan.why_not:
        async with acting_for(*who) as (db, tenant):
            work.scope = await service.access_of(db, tenant)
        work.result = Result(
            about="", statements=[], facts=[], notes=[], removed=0, why_not=plan.why_not
        )
        return
    scope, compare, where = scope_for(plan, known, names)
    # The rights and the consent are checked again, because the first request took a while.
    async with acting_for(*who) as (db, tenant):
        settings = await service.assert_enabled(db, tenant)
        work.scope = await service.access_of(db, tenant)
        facts = await answer(
            db,
            tenant,
            names,
            plan,
            scope,
            compare,
            now,
            today,
            share_usage_names=settings.share_usage_names,
        )
    about = f"{days_text(scope)}, {where}"
    if compare:
        about += f", compared with {days_text(compare)}"
    await _write(work, provider, facts, about, question)


async def _write(
    work: Work, provider: Provider, facts: Facts, about: str, question: str | None
) -> None:
    """Let the model put the facts into words, and keep only what the facts confirm."""
    if not facts.items:
        raise ApiError(409, "no_data", "There is no data for these days.")
    asked = f"<question>{question}</question>\n" if question else ""
    rows = "\n".join(f"{fact.id} | {fact.text}" for fact in facts.items)
    written = await provider.ask(
        WRITE, f"<days_and_people>{about}</days_and_people>\n{asked}<facts>\n{rows}\n</facts>", Text
    )
    work.tokens += written.tokens
    work.model = written.model
    known = {fact.id: fact for fact in facts.items}
    kept = [
        statement
        for statement in written.output.statements
        if is_supported(statement.text, statement.facts, known, about)
    ]
    if not kept:
        raise ApiError(502, "not_confirmed", "No statement matched the numbers.")
    reveal = facts.names.reveal
    work.result = Result(
        about=reveal(about),
        statements=[
            StatementOut(
                role=statement.role,
                text=reveal(statement.text),
                facts=[i for i in dict.fromkeys(statement.facts) if i in known],
            )
            for statement in kept
        ],
        facts=[
            FactOut(id=fact.id, label=reveal(fact.label), value=reveal(fact.value))
            for fact in facts.items
        ],
        notes=facts.notes,
        removed=len(written.output.statements) - len(kept),
    )
