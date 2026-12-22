import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from anyio.to_thread import run_sync
from fastapi import APIRouter, FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app import models  # noqa: F401  # registers every mapper before the first query
from app.admin.router import router as admin_router
from app.admin.support import router as support_router
from app.ai.router import router as ai_router
from app.analytics.router import analytics, categories
from app.attendance.router import attendance, leave
from app.audit.router import router as audit_router
from app.auth.router import router as auth_router
from app.auth.second_factor import router as second_factor_router
from app.billing.api_usage import keep_flushing
from app.billing.router import router as billing_router
from app.core.config import get_settings
from app.core.db import assert_unprivileged_role, get_engine
from app.core.error_tracking import start_error_tracking
from app.core.errors import ErrorResponse, install_error_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware
from app.core.redis import get_redis
from app.core.storage import get_storage, is_configured
from app.devices.router import agent as agent_router
from app.devices.router import devices as devices_router
from app.employees.router import employees, invitations
from app.health.platform import numbers
from app.health.router import router as health_router
from app.live.router import router as live_router
from app.monitoring.router import activity, policies
from app.monitoring.router import agent as monitoring_agent_router
from app.notifications.router import router as notifications_router
from app.organizations.router import members, organizations, roles
from app.portal.router import portal
from app.reports.router import router as reports_router
from app.reports.schedules import router as schedules_router
from app.screenshots.router import agent as screenshot_agent_router
from app.screenshots.router import screenshots
from app.structure.router import router as structure_router


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    await assert_unprivileged_role()
    get_logger(__name__).info("api_started", environment=get_settings().environment)
    if is_configured() and not get_settings().is_deployed:
        await run_sync(get_storage().create_bucket)
    stop = asyncio.Event()
    usage = asyncio.create_task(keep_flushing(stop))
    yield
    stop.set()
    await usage
    await get_engine().dispose()
    await get_redis().aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    start_error_tracking("api")
    app = FastAPI(
        title="WorkPulse AI API",
        version=settings.release,
        lifespan=_lifespan,
        openapi_url=None if settings.is_deployed else "/api/openapi.json",
        docs_url=None if settings.is_deployed else "/api/docs",
        redoc_url=None,
    )
    install_error_handlers(app)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Organization-ID", "X-Request-ID"],
        )
    app.add_middleware(RequestContextMiddleware, hsts=settings.is_deployed)

    v1 = APIRouter(
        prefix="/api/v1",
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429)},
    )
    for router in (
        auth_router,
        second_factor_router,
        organizations,
        members,
        roles,
        structure_router,
        employees,
        invitations,
        portal,
        agent_router,
        devices_router,
        monitoring_agent_router,
        screenshot_agent_router,
        screenshots,
        policies,
        activity,
        attendance,
        leave,
        audit_router,
        live_router,
        analytics,
        categories,
        reports_router,
        schedules_router,
        notifications_router,
        ai_router,
        billing_router,
        support_router,
        admin_router,
    ):
        v1.include_router(router)
    app.include_router(v1)
    app.include_router(health_router)

    # Not under /api, so the public ingress never routes to it.
    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest() + await numbers(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
