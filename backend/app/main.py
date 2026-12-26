"""The ASGI application: ``uvicorn --factory app.main:create_app``.

The factory builds the application's state -- settings, the database engine
and its sessions, the Redis client (``app.core.state.Core``) -- puts it on
the app, and returns the app inside the request-id middleware of
``primer_report`` (``PrimerReport.install``), not the ``FastAPI`` object.
The lifespan runs the access checks of ``app.access.startup`` before the
first request and disposes of the engine and closes Redis at the end.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from functools import partial

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route
from starlette.types import ASGIApp

from app.access.comms import CommsClient
from app.access.login import router as login_router
from app.access.router import router as access_router
from app.access.startup import check_at_start
from app.agent.autoupdate import hook_router
from app.agent.autoupdate import router as auto_router
from app.agent.box import install_agent_refusals
from app.agent.connect import box_router as running_box_router
from app.agent.connect import router as connect_router
from app.agent.declared import router as declared_router
from app.agent.manage import router as manage_router
from app.agent.people import router as servers_router
from app.agent.router import router as agent_router
from app.backups.agent import router as backups_agent_router
from app.backups.people import router as backups_router
from app.config import Settings
from app.core.database import (
    at_head,
    make_engine,
    make_sessions,
    read_revision,
    script_head,
)
from app.core.errors import Unhandled, install_error_handlers
from app.core.origin import EXPOSED, HEADERS, METHODS, OriginGuard
from app.core.redis import REDIS, make_redis, ping
from app.core.state import Core, install
from app.editions import EDITIONS
from app.fleet.card import router as card_router
from app.fleet.router import router as fleet_router
from app.github.app import GitHubApp
from app.github.lists import router as repos_router
from app.mcp import book
from app.mcp.server import PATH as MCP_PATH
from app.mcp.server import build as build_mcp
from app.ops.replace import router as replace_router
from app.ops.repo import OpsPlaces, OpsRepo
from app.ops.router import router as passport_router
from app.passports.changes import router as changes_router
from app.passports.known import router as known_secrets_router
from app.passports.storage import fleet_router as every_store_router
from app.passports.storage import router as store_router
from app.passports.work import worker
from app.runs.router import router as runs_router
from app.seams import PROVIDES, requires_satisfied, settings_values
from primer_report import Limits, PrimerReport, Seams

SERVICE = "primer-panel"

# The largest request body the backend accepts, reported in /health.limits
# for the machine to compare with routes.api.max_body of primer.yaml.
MAX_UPLOAD_MB = 1

logger = logging.getLogger(__name__)


BACKGROUND = True
"""The passports' background work runs in the app (DM-246); the tests turn it
off and run its rounds themselves (``work_once``)."""


def panel_warnings() -> list[str]:
    """What the Panel does not as its owner meant and still works (protocol
    1.19): none yet -- the place for the first one."""
    return []


def create_app(
    settings: Settings | None = None,
    comms_transport: httpx.AsyncBaseTransport | None = None,
    ops_places: OpsPlaces | None = None,
) -> ASGIApp:
    """Build the app; the settings default to the environment.

    ``comms_transport`` is the seam of the tests: a stand-in of comms' sign-in
    module by its form. The application itself has none (DM-150).
    ``ops_places`` -- where the clone of primer-ops and its two keys are; the
    stack's own paths unless a test names others (DM-158)."""
    settings = settings or Settings()
    engine = make_engine(settings.database_url.get_secret_value())
    redis = make_redis(settings.redis_url.get_secret_value())
    comms = None
    if settings.comms_api_url and settings.comms_service_token is not None:
        comms = CommsClient(
            settings.comms_api_url,
            settings.comms_service_token.get_secret_value(),
            comms_transport,
        )
    core = Core(
        settings=settings,
        engine=engine,
        sessions=make_sessions(engine),
        redis=redis,
        comms=comms,
        ops=OpsRepo(settings.ops_repo, ops_places or OpsPlaces()),
        # DM-235: the option `github` on -- the Panel reads GitHub by its app
        github=GitHubApp(settings.github_app_id) if settings.github_app else None,
    )
    head = script_head()
    # DM-249: the Panel's /mcp -- one per application: its session manager
    # runs once, in the lifespan
    mcp = build_mcp(core)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "edition %s, migrations head %s",
            settings.edition,
            head,
            extra={
                "event": "app.started",
                "ctx": {"edition": settings.edition, "script_head": head},
            },
        )
        work = None
        people = None
        try:
            await check_at_start(engine, redis, settings, head)
            if BACKGROUND:
                # DM-246: the passports' background work -- the box's files,
                # the copies in primer-ops, the move after migration 0007
                work = asyncio.create_task(worker(core, core.wake))
                # DM-249: the people who may connect an AI assistant, in
                # comms' book -- at the start, after a change, every ten minutes
                people = asyncio.create_task(book.worker(core, core.book))
            # DM-249: the SDK of /mcp runs each request in its task group
            async with mcp.session_manager.run():
                yield
        finally:
            for task in (work, people):
                if task is not None:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
            await engine.dispose()
            await redis.aclose()
            if comms is not None:
                await comms.aclose()

    # No /docs, /redoc or /openapi.json: the API's own description is not
    # served on the API's domain (DM-149).
    app = FastAPI(
        title=SERVICE,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    install(app, core)
    install_error_handlers(app)
    # The last added is the outermost: CORS answers the preflight and puts
    # its headers on every answer to the frontend, the guard's refusal too.
    # DM-244 fix: an error no handler answered -- answered inside CORS
    app.add_middleware(Unhandled)
    app.add_middleware(OriginGuard, frontend_origin=settings.frontend_origin)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=METHODS,
        allow_headers=HEADERS,
        expose_headers=EXPOSED,
    )
    app.include_router(access_router)
    app.include_router(login_router)
    app.include_router(servers_router)
    app.include_router(connect_router)  # DM-241
    app.include_router(running_box_router)  # DM-317
    app.include_router(manage_router)  # DM-252
    app.include_router(declared_router)  # DM-323
    app.include_router(auto_router)  # DM-325
    app.include_router(hook_router)  # DM-325: outside /api/v1, a token
    app.include_router(backups_agent_router)  # DM-228
    app.include_router(backups_router)  # DM-228
    app.include_router(known_secrets_router)  # DM-310
    app.include_router(changes_router)  # DM-310
    app.include_router(replace_router)  # DM-244
    app.include_router(store_router)  # DM-246
    app.include_router(every_store_router)  # DM-246
    app.include_router(agent_router)
    app.include_router(fleet_router)
    app.include_router(card_router)  # DM-323
    app.include_router(repos_router)  # DM-235
    app.include_router(runs_router)
    app.include_router(passport_router)
    # DM-249: exactly /mcp, every method, no redirect of a trailing slash (an
    # MCP client's POST may not follow one); the gate sees the raw scope. Its
    # metadata as a protected resource (RFC 9728): comms-auth signs in.
    app.router.routes.append(Route(MCP_PATH, mcp.asgi, include_in_schema=False))
    app.router.routes.extend(mcp.routes)
    install_agent_refusals(app)
    report = PrimerReport(
        service=SERVICE,
        release=settings.release,
        commit=settings.commit,
        edition=settings.edition,
        modules=list(EDITIONS[settings.edition]),
        limits=Limits(max_upload_mb=MAX_UPLOAD_MB),
        # What primer.yaml provides and whether the seams it takes have their
        # values: app/seams.py, held equal to primer.yaml by a test (DM-212)
        seams=Seams(
            provides=list(PROVIDES),
            requires_satisfied=requires_satisfied(settings_values(settings)),
        ),
        db=partial(read_revision, engine),
        head_checks={"schema": at_head(head)},
        checks={REDIS: partial(ping, redis)},
        details=lambda: {"script_head": head},
        # DM-338 (protocol 1.19): the Panel's own warnings -- none yet (the
        # dispatcher's R4): the key is left out of /health
        warnings=panel_warnings,
    )
    return report.install(app)
