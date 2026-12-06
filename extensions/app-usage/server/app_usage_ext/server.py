"""App Usage MCP server (SPEC-P6.4). Read-only: it reads `collectors.db`, which the core's scheduler writes.

Runs on the core runtime (D-46) and reuses `app.core.app_usage_sources` (the same summary as
`GET /api/v1/app-usage/summary`). It never imports the app's config: the file and timezone come in the core's JSON
context. Logs go to stderr.
"""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from app.core.brand import ENV_PREFIX

CONTEXT_ENV = f"{ENV_PREFIX}_EXTENSION_CONTEXT"  # same name as app/extensions/core_runtime.py (tested)
UNAVAILABLE = "app usage data is not available"

logger = logging.getLogger("app_usage_ext")


class AppUsageUnavailable(RuntimeError):
    """No context from the core, or collectors.db can't be read."""


@dataclass(frozen=True, slots=True)
class AppUsageContext:
    collectors_db: str
    timezone: str


def context_from_env(environ: Mapping[str, str] | None = None) -> AppUsageContext:
    text = (os.environ if environ is None else environ).get(CONTEXT_ENV)
    try:
        data = json.loads(text or "")
        ctx = AppUsageContext(data["collectors_db"], data.get("timezone") or "UTC")
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise AppUsageUnavailable(UNAVAILABLE) from e
    if not isinstance(ctx.collectors_db, str) or not ctx.collectors_db:
        raise AppUsageUnavailable(UNAVAILABLE)
    return ctx


def open_sources(ctx: AppUsageContext) -> Any:
    """`AppUsageSources` over the collectors file. Lazy imports keep a missing context cheap."""
    from pathlib import Path

    from sqlalchemy import create_engine

    from app.collectors import CollectorStore
    from app.core.app_usage_sources import AppUsageSources

    engine = create_engine(f"sqlite:///{Path(ctx.collectors_db).as_posix()}")
    return AppUsageSources(CollectorStore(engine), ctx.timezone)


def summary(sources: Any, period: str) -> dict[str, Any]:
    from sqlalchemy.exc import SQLAlchemyError

    try:
        return sources.summary("week" if period == "week" else "day")
    except SQLAlchemyError as e:
        logger.warning("app usage read failed: %s", type(e).__name__)
        raise AppUsageUnavailable(UNAVAILABLE) from e


def build_server(sources: Callable[[], Any]) -> Any:
    from mcp.server import MCPServer

    server = MCPServer("app-usage")
    cache: list[Any] = []

    @server.tool()
    def app_usage_summary(period: Literal["day", "week"] = "day") -> dict[str, Any]:
        """Screen time for today ("day") or the last 7 days ("week"): total seconds, the apps used most (process
        name, seconds, share, sessions) and seconds per day. Idle time is not counted; window titles are never
        stored. Read-only."""
        if not cache:
            cache.append(sources())
        return summary(cache[0], period)

    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")  # stderr
    build_server(lambda: open_sources(context_from_env())).run()
