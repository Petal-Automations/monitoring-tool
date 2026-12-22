import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, func, null, select, update
from sqlalchemy.dialects.postgresql import insert

from app.attendance import service as attendance
from app.attendance.calculation import DAY, day_start
from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.core import storage
from app.core.errors import ApiError, forbidden, not_found
from app.core.integrity import flush_or_reject
from app.devices.service import CurrentDevice, clock_correction
from app.employees.models import Employee
from app.employees.service import get_employee, visible_to, work_plan
from app.monitoring import service
from app.monitoring.models import (
    ActivitySpan,
    MonitoringPolicy,
    PolicyAssignment,
    UsageKind,
    UsageSpan,
)
from app.monitoring.schemas import (
    AcceptNoticeIn,
    ActivityBatch,
    AssignIn,
    BatchOut,
    DevicePolicy,
    PolicyIn,
    PolicyOut,
    PolicyPatch,
    SpanIn,
    Target,
    Timeline,
    TimelineEntry,
    UsageTotal,
    Window,
)
from app.organizations.permissions import Permission
from app.screenshots.models import Screenshot
from app.structure.models import Team

policies = APIRouter(prefix="/policies", tags=["monitoring policies"])
activity = APIRouter(prefix="/activity", tags=["activity"])
agent = APIRouter(prefix="/devices", tags=["device agent"])

Reader = Annotated[TenantContext, Depends(tenant_with(Permission.POLICIES_READ))]
Manager = Annotated[TenantContext, Depends(tenant_with(Permission.POLICIES_MANAGE))]
Viewer = Annotated[TenantContext, Depends(tenant_with(Permission.ACTIVITY_READ))]

DUPLICATE = "Another policy already has that name."


# Policies


async def _out(db: DbSession, found: Sequence[MonitoringPolicy]) -> list[PolicyOut]:
    ids = [p.id for p in found]
    teams = await db.execute(
        select(PolicyAssignment.policy_id, Team.id, Team.name)
        .join(Team, Team.id == PolicyAssignment.team_id)
        .where(PolicyAssignment.policy_id.in_(ids))
        .order_by(Team.name)
    )
    people = await db.execute(
        select(PolicyAssignment.policy_id, Employee.id, Employee.full_name)
        .join(Employee, Employee.id == PolicyAssignment.employee_id)
        .where(PolicyAssignment.policy_id.in_(ids))
        .order_by(Employee.full_name)
    )
    targets: dict[str, dict[uuid.UUID, list[Target]]] = {"teams": {}, "employees": {}}
    for field, rows in (("teams", teams), ("employees", people)):
        for policy_id, target_id, name in rows:
            targets[field].setdefault(policy_id, []).append(Target(id=target_id, name=name))
    return [
        PolicyOut(
            **PolicyIn.model_validate(p, from_attributes=True).model_dump(),
            id=p.id,
            is_default=p.is_default,
            teams=targets["teams"].get(p.id, []),
            employees=targets["employees"].get(p.id, []),
            data_collected=service.describe(p),
        )
        for p in found
    ]


async def _policy(
    db: DbSession, tenant: TenantContext, policy_id: uuid.UUID, *, lock: bool = False
) -> MonitoringPolicy:
    query = select(MonitoringPolicy).where(
        MonitoringPolicy.id == policy_id, MonitoringPolicy.organization_id == tenant.org_id
    )
    policy = await db.scalar(query.with_for_update() if lock else query)
    if policy is None:
        raise not_found("The policy")
    return policy


def _check(policy: MonitoringPolicy) -> None:
    details = (policy.record_applications, policy.record_websites, policy.take_screenshots)
    if any(details) and not policy.record_activity:
        raise ApiError(
            422, "activity_required", "Turn on activity before anything else is recorded."
        )
    if policy.take_screenshots and not storage.is_configured():
        raise ApiError(
            409, "storage_missing", "Screenshots need object storage, which is not set up."
        )


def _audit(
    db: DbSession,
    request: Request,
    tenant: TenantContext,
    action: str,
    policy_id: uuid.UUID,
    details: dict[str, object] | None = None,
) -> None:
    audit.record(
        db,
        request,
        action,
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="policy",
        target_id=policy_id,
        details=details,
    )


@policies.get("")
async def list_policies(db: DbSession, tenant: Reader) -> list[PolicyOut]:
    rows = await db.scalars(
        select(MonitoringPolicy)
        .where(MonitoringPolicy.organization_id == tenant.org_id)
        .order_by(MonitoringPolicy.is_default.desc(), MonitoringPolicy.name)
    )
    return await _out(db, rows.all())


@policies.get("/{policy_id}")
async def get_policy(policy_id: uuid.UUID, db: DbSession, tenant: Reader) -> PolicyOut:
    return (await _out(db, [await _policy(db, tenant, policy_id)]))[0]


@policies.post("", status_code=201)
async def create_policy(
    body: PolicyIn, request: Request, db: DbSession, tenant: Manager
) -> PolicyOut:
    policy = MonitoringPolicy(
        id=uuid.uuid4(), organization_id=tenant.org_id, is_default=False, **body.model_dump()
    )
    _check(policy)
    db.add(policy)
    await flush_or_reject(db, DUPLICATE)
    _audit(db, request, tenant, "policy.created", policy.id, body.model_dump(mode="json"))
    return (await _out(db, [policy]))[0]


@policies.patch("/{policy_id}")
async def update_policy(
    policy_id: uuid.UUID, body: PolicyPatch, request: Request, db: DbSession, tenant: Manager
) -> PolicyOut:
    """Change a policy. Agents show the new notice and follow the change once it is accepted."""
    policy = await _policy(db, tenant, policy_id, lock=True)
    changes = {}
    for field, value in body.changes().items():
        old = getattr(policy, field)
        if old != value:
            changes[field] = {"from": old, "to": value}
            setattr(policy, field, value)
    if changes:
        _check(policy)
        await flush_or_reject(db, DUPLICATE)
        if "screenshot_keep_days" in changes:
            await db.execute(
                update(Screenshot)
                .where(Screenshot.policy_id == policy.id)
                .values(
                    expires_at=Screenshot.taken_at + timedelta(days=policy.screenshot_keep_days)
                )
            )
        _audit(db, request, tenant, "policy.updated", policy.id, dict(changes))
    return (await _out(db, [policy]))[0]


@policies.delete("/{policy_id}", status_code=204)
async def delete_policy(
    policy_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> Response:
    """Delete a policy. Its teams and employees get the next one that applies to them."""
    policy = await _policy(db, tenant, policy_id, lock=True)
    if policy.is_default:
        raise ApiError(409, "default_policy", "The default policy cannot be deleted.")
    await db.delete(policy)
    _audit(db, request, tenant, "policy.deleted", policy.id, {"name": policy.name})
    return Response(status_code=204)


@policies.post("/{policy_id}/assign")
async def assign_policy(
    policy_id: uuid.UUID, body: AssignIn, request: Request, db: DbSession, tenant: Manager
) -> PolicyOut:
    if Permission.EMPLOYEES_READ_ALL not in tenant.permissions:
        raise forbidden("You need access to every team to assign policies.")
    policy = await _policy(db, tenant, policy_id, lock=True)
    # A team or person has one policy, so an assignment here ends the one elsewhere.
    await db.execute(
        delete(PolicyAssignment).where(
            PolicyAssignment.organization_id == tenant.org_id,
            (PolicyAssignment.policy_id == policy.id)
            | PolicyAssignment.team_id.in_(body.team_ids)
            | PolicyAssignment.employee_id.in_(body.employee_ids),
        )
    )
    db.add_all(
        [
            PolicyAssignment(organization_id=tenant.org_id, policy_id=policy.id, **target)
            for target in (
                *({"team_id": i} for i in body.team_ids),
                *({"employee_id": i} for i in body.employee_ids),
            )
        ]
    )
    await flush_or_reject(db, "Someone else just assigned one of these. Try again.")
    _audit(
        db,
        request,
        tenant,
        "policy.assigned",
        policy.id,
        {"teams": len(body.team_ids), "employees": len(body.employee_ids)},
    )
    return (await _out(db, [policy]))[0]


# Requests from the agent


@agent.get("/{device_id}/policy")
async def device_policy(db: DbSession, current: CurrentDevice) -> DevicePolicy:
    now = datetime.now(UTC)
    employee = await db.get_one(Employee, current.device.employee_id)
    policy = await service.policy_for(db, employee)
    lines = service.describe(policy)
    version = service.notice_version(lines)
    windows = (
        await service.recording_windows(db, employee, now)
        if policy.only_scheduled_hours
        else service.always(now)
    )
    return DevicePolicy(
        notice_version=version,
        data_collected=lines,
        accepted=current.device.notice_version == version,
        record_activity=policy.record_activity,
        record_applications=policy.record_applications,
        record_websites=policy.record_websites,
        take_screenshots=policy.take_screenshots,
        screenshot_seconds=policy.screenshot_seconds,
        screenshot_keep_days=policy.screenshot_keep_days,
        idle_after_seconds=policy.idle_after_minutes * 60,
        excluded_applications=policy.excluded_applications,
        excluded_websites=policy.excluded_websites,
        windows=[Window(start=start, end=end) for start, end in windows],
    )


@agent.post("/{device_id}/notice")
async def accept_notice(
    body: AcceptNoticeIn, request: Request, db: DbSession, current: CurrentDevice
) -> DevicePolicy:
    """The employee has read the current notice on this computer and accepted it."""
    device = current.device
    employee = await db.get_one(Employee, device.employee_id)
    policy = await service.policy_for(db, employee)
    lines = service.describe(policy)
    if body.notice_version != service.notice_version(lines):
        raise ApiError(409, "notice_changed", "The notice has changed. Read the current one.")
    if device.notice_version != body.notice_version:
        device.notice_version = body.notice_version
        device.accepted_kinds = service.recorded_kinds(policy)
        device.notice_waiting = False
        audit.record(
            db,
            request,
            "device.notice_accepted",
            actor_id=employee.user_id,
            org_id=device.organization_id,
            target_type="device",
            target_id=device.id,
            details={"data_collected": lines},
        )
    return await device_policy(db, current)


@agent.post("/{device_id}/activity")
async def store_activity(body: ActivityBatch, db: DbSession, current: CurrentDevice) -> BatchOut:
    """Store spans of time. Anything that the policy does not allow is dropped, not stored."""
    device = current.device
    now = datetime.now(UTC)
    correction = clock_correction(body.sent_at, now)
    employee = await db.get_one(Employee, device.employee_id)
    policy = await service.policy_for(db, employee)
    received = len(body.activity) + len(body.usage)
    # Both the organization's current decision and the employee's acceptance have to cover a kind.
    allowed = set(service.recorded_kinds(policy)) & set(device.accepted_kinds)
    common = {
        "organization_id": device.organization_id,
        "device_id": device.id,
        "employee_id": employee.id,
    }

    def times(span: SpanIn) -> dict[str, datetime]:
        return {
            "started_at": span.started_at - correction,
            "ended_at": min(span.ended_at - correction, now),
        }

    def past(span: SpanIn) -> bool:
        return span.started_at - correction < now

    spans = [
        {**common, "id": s.id, "kind": s.kind, **times(s)}
        for s in body.activity
        if "activity" in allowed and past(s)
    ]
    usage = [
        {**common, "id": s.id, "kind": s.kind, "name": s.name, **times(s)}
        for s in body.usage
        if s.kind in allowed
        and past(s)
        and not (
            s.kind == UsageKind.WEBSITE and service.is_excluded(s.name, policy.excluded_websites)
        )
    ]
    stored = 0
    touched: list[datetime] = []
    for model, rows in ((ActivitySpan, spans), (UsageSpan, usage)):
        if not rows:
            continue
        result = await db.execute(
            insert(model).values(rows).on_conflict_do_nothing().returning(model.started_at)
        )
        starts = list(result.scalars())
        stored += len(starts)
        if model is ActivitySpan:
            touched = starts
    if touched:
        await attendance.recalculate(db, employee, touched)
    return BatchOut(stored=stored, ignored=received - stored)


# Reading


async def recorded(
    db: DbSession,
    employee: Employee,
    model: type[ActivitySpan] | type[UsageSpan],
    begins: datetime,
    ends: datetime,
) -> list[TimelineEntry]:
    """What was recorded in this time. Spans without a gap between them become one entry."""
    name = UsageSpan.name if model is UsageSpan else null()
    rows = await db.execute(
        select(model.kind, name, model.started_at, model.ended_at)
        .where(
            model.employee_id == employee.id,
            model.started_at < ends,
            model.ended_at > begins,
            model.started_at > begins - DAY,  # spans are short, so the index can be used
        )
        .order_by(model.started_at, model.id)
    )
    merged: list[TimelineEntry] = []
    for kind, label, start, end in rows:
        last = merged[-1] if merged else None
        if last and (last.kind, last.name) == (kind, label) and start <= last.ended_at:
            last.ended_at = max(last.ended_at, end)
        else:
            merged.append(TimelineEntry(kind=kind, name=label, started_at=start, ended_at=end))
    return merged


async def build_timeline(db: DbSession, employee: Employee, day: date) -> Timeline:
    plan = await work_plan(db, employee, datetime.now(UTC))
    zone, hours = ZoneInfo(plan.timezone), service.hours_of(plan.schedule)
    begins, ends = day_start(day, hours, zone), day_start(day + DAY, hours, zone)

    return Timeline(
        employee_id=employee.id,
        employee_name=employee.full_name,
        timezone=plan.timezone,
        begins_at=begins,
        ends_at=ends,
        activity=await recorded(db, employee, ActivitySpan, begins, ends),
        usage=await recorded(db, employee, UsageSpan, begins, ends),
    )


@activity.get("/timeline")
async def timeline(employee_id: uuid.UUID, day: date, db: DbSession, tenant: Viewer) -> Timeline:
    return await build_timeline(db, await get_employee(db, tenant, employee_id), day)


async def _usage(
    db: DbSession,
    tenant: TenantContext,
    kind: UsageKind,
    first_day: date,
    last_day: date,
    employee_id: uuid.UUID | None,
    team_id: uuid.UUID | None,
) -> list[UsageTotal]:
    zone = await attendance.check_range(db, tenant, first_day, last_day)
    seconds = func.sum(func.extract("epoch", UsageSpan.ended_at - UsageSpan.started_at))
    query = (
        select(UsageSpan.name, seconds, func.count(UsageSpan.employee_id.distinct()))
        .join(Employee, Employee.id == UsageSpan.employee_id)
        .where(
            UsageSpan.organization_id == tenant.org_id,
            UsageSpan.kind == kind,
            UsageSpan.started_at >= datetime.combine(first_day, datetime.min.time(), zone),
            UsageSpan.started_at < datetime.combine(last_day + DAY, datetime.min.time(), zone),
            visible_to(tenant),
        )
        .group_by(UsageSpan.name)
        .order_by(seconds.desc(), UsageSpan.name)
        .limit(100)
    )
    if employee_id:
        query = query.where(UsageSpan.employee_id == employee_id)
    if team_id:
        query = query.where(Employee.team_id == team_id)
    return [
        UsageTotal(name=name, seconds=round(total), employees=people)
        for name, total, people in await db.execute(query)
    ]


@activity.get("/applications")
async def applications(
    first_day: date,
    last_day: date,
    db: DbSession,
    tenant: Viewer,
    employee_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
) -> list[UsageTotal]:
    """The 100 most used programs. Days follow the organization's time zone."""
    return await _usage(
        db, tenant, UsageKind.APPLICATION, first_day, last_day, employee_id, team_id
    )


@activity.get("/websites")
async def websites(
    first_day: date,
    last_day: date,
    db: DbSession,
    tenant: Viewer,
    employee_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
) -> list[UsageTotal]:
    """The 100 most used website domains. Days follow the organization's time zone."""
    return await _usage(db, tenant, UsageKind.WEBSITE, first_day, last_day, employee_id, team_id)
