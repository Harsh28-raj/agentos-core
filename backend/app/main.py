import logging
import os
from contextlib import asynccontextmanager, nullcontext

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.checkpointer import open_checkpointer
from app.core import brand, config
from app.db.postgres import engine, init_db
from app.db.sqlite_tuning import optimize_async
from app.routers.app_usage import router as app_usage_router
from app.routers.auth import router as auth_router
from app.routers.brief import router as brief_router
from app.routers.calendar import router as calendar_router
from app.routers.chat import router as chat_router
from app.routers.ext_host import router as ext_host_router
from app.routers.extensions import router as extensions_router
from app.routers.fast import router as fast_router
from app.routers.google_desktop import router as google_desktop_router
from app.routers.health import router as health_router
from app.routers.integrations import router as integrations_router
from app.routers.logs import router as logs_router
from app.routers.mail import router as mail_router
from app.routers.notifications import router as notifications_router
from app.routers.search import router as search_router
from app.routers.settings import router as settings_router
from app.routers.system import router as system_router
from app.routers.upload import router as upload_router
from app.routers.usage import router as usage_router
from app.routers.watches import router as watches_router
from app.scheduler.lifespan import background_jobs

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(brand.NAME)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    _warm_app_catalog()
    try:
        async with _content_search() as content_search, _file_search() as file_search:
            app_jobs = _app_jobs(content_search, file_search)
            jobs = (background_jobs(extra_jobs=app_jobs, app_usage=_app_usage_collector())
                    if config.SCHEDULER_ENABLED else nullcontext())
            async with open_checkpointer() as (saver, kind), jobs as background, _extensions(app) as extensions:
                app.state.checkpointer_kind = kind
                app.state.background = background  # scheduler + collectors, or None when disabled
                app.state.health = _health(background)  # health report sources (SPEC-P2.5), or None
                app.state.brief = _brief(background, app.state.health)  # Morning Brief (SPEC-P6.5), or None
                app.state.app_usage = _app_usage(background)  # screen time (SPEC-P6.4), or None
                app.state.content_search = content_search  # SPEC-P4.3 (desktop + scheduler), or None
                app.state.file_search = file_search  # SPEC-P4.5 (desktop + scheduler), or None
                app.state.extensions = extensions  # ExtensionHost (desktop mode), or None
                app.state.graph = _build_graph(saver, extensions)
                yield
    finally:
        await optimize_async(engine)  # refresh SQLite planner statistics; no-op on Postgres


def _warm_app_catalog() -> None:
    """The palette's app list takes seconds to build (SPEC-P6.3): start it now, in the background. Desktop only."""
    if config.DESKTOP:
        from app.routers.fast import get_fast_commands
        get_fast_commands().warm()


def _search_enabled() -> bool:
    """Search indexes the local disks: desktop mode with background jobs on (SPEC-P4.3, P4.5)."""
    return config.DESKTOP and config.SCHEDULER_ENABLED


def _content_search():
    """Content index + extractor + embedder (SPEC-P4.3)."""
    if not _search_enabled():
        return nullcontext()
    from app.core.content_search import open_content_search
    return open_content_search()


def _file_search():
    """Filename index of every fixed drive + watcher + first scan (SPEC-P4.5)."""
    if not _search_enabled():
        return nullcontext()
    from app.core.file_search import open_file_search
    return open_file_search()


def _app_usage_collector():
    """Foreground-window sampling (SPEC-P6.4): desktop mode only, never on a server."""
    if not config.DESKTOP:
        return None
    from app.core.app_usage_sources import app_usage_collector
    from app.platform import current
    return app_usage_collector(current())


def _app_usage(background):
    if background is None:
        return None
    from app.core.app_usage_sources import AppUsageSources
    return AppUsageSources(background.collectors.store, config.DEFAULT_TIMEZONE)


def _health(background):
    if background is None:
        return None
    from app.core.health_sources import HealthSources
    from app.platform import current
    return HealthSources(background.collectors.store, current())


def _brief(background, health):
    """Desktop + scheduler only: the brief, with its warm job added to the running scheduler (it needs the health
    sources, which exist only once the collectors are open)."""
    if background is None or not config.DESKTOP:
        return None
    from app.core.brief_jobs import brief_warm_job, build_brief
    brief = build_brief(health.report if health is not None else lambda: None)
    job = brief_warm_job(brief)
    background.scheduler.register(job.name, job.job, job.interval_s, job.jitter_s)
    return brief


def _app_jobs(content_search=None, file_search=None):
    """Scheduler jobs owned by the app (not the collectors package). Desktop only: one local user."""
    if not config.DESKTOP:
        return ()
    from app.core.usage_jobs import usage_refresh_job
    from app.core.watch_jobs import watch_poll_job
    return (usage_refresh_job(), watch_poll_job(),
            *(s.job() for s in (content_search, file_search) if s is not None))


def _extensions(app: FastAPI):
    """Extensions start in the background and stop on shutdown (SPEC-P2.3). Desktop mode only."""
    if not config.EXTENSIONS_ENABLED:
        return nullcontext()
    from app.core import settings_store
    from app.core.extension_context import build_context
    from app.extensions import default_roots
    from app.extensions.host import default_builtin_dir, open_extension_host
    from app.extensions.host_api import HostAccess, HostTokens
    from app.platform import current
    disabled = settings_store.app_setting(current().config_file(), "disabled_extensions")  # SPEC-P2.6
    app.state.host_tokens = HostTokens()  # extension → core host API (SPEC-P5.4b, D-48)
    host_access = HostAccess(app.state.host_tokens, lambda: f"http://127.0.0.1:{config.PORT}")
    return open_extension_host(default_roots(default_builtin_dir()), core_context=build_context, disabled=disabled,
                               host_access=host_access)


def _build_graph(saver, extensions=None):
    """The supervisor graph, or None (chat endpoints then answer 503 with a clear reason)."""
    if not config.GROQ_API_KEY:
        # Without a key every message would wait through the client's retries and then fail
        # with a vague error. Answer 503 with a clear reason instead (see routers/chat.get_graph).
        logger.warning("GROQ_API_KEY is not set: chat is disabled until it is configured.")
        return None
    try:
        from app.ai.agents.supervisor import build_supervisor_graph
        return build_supervisor_graph(checkpointer=saver, extensions=extensions)
    except Exception as e:
        # Keep auth/health endpoints up; chat endpoints answer 503
        logger.error(f"Could not build the agent graph: {e}")
        return None


app = FastAPI(
    title=f"{brand.DISPLAY_NAME} Backend Engine",
    description="The Personal AI Operating System Backend Engine with Multi-Agent Supervisor",
    version="1.1.0",
    lifespan=lifespan,
)

# Auth uses bearer tokens in the Authorization header, never cookies, so credentials
# are not needed cross-origin. Restrict origins in production with CORS_ORIGINS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)



@app.middleware("http")
async def desktop_host_guard(request: Request, call_next):
    """Desktop mode: only requests addressed to localhost, so a web page can't reach the API through DNS
    rebinding. This is in addition to the local token (get_current_user), never instead of it."""
    if config.DESKTOP:
        from app.core.desktop import host_allowed
        if not host_allowed(request.headers.get("host", "")):
            return JSONResponse(status_code=403, content={"detail": "Host not allowed in desktop mode"})
    return await call_next(request)


app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(upload_router)
app.include_router(logs_router)
app.include_router(integrations_router)
app.include_router(system_router)
app.include_router(usage_router)
app.include_router(settings_router)
app.include_router(health_router)
app.include_router(extensions_router)
app.include_router(search_router)
app.include_router(app_usage_router)
app.include_router(calendar_router)
app.include_router(ext_host_router)
app.include_router(mail_router)
app.include_router(watches_router)
app.include_router(notifications_router)
app.include_router(brief_router)
app.include_router(fast_router)
app.include_router(google_desktop_router)


@app.get("/health")
async def health():
    """Liveness for the desktop shell (SPEC-P1.3): no auth and no data. Readiness details: /api/v1/system/status."""
    return {"status": "ok"}


@app.get("/")
async def root():
    return {"status": f"{brand.DISPLAY_NAME} Backend is running smoothly! 🚀"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", 10000)))
