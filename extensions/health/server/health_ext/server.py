"""Health MCP server (SPEC-P2.5). Read-only: it reads `collectors.db`, which the core's scheduler writes.

Runs on the core runtime (D-46) and reuses `app.core.health_sources` (the same report as `GET /api/v1/health/report`).
It never imports the app's config: the collectors file comes in the core's JSON context. Logs go to stderr.
"""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping
from typing import Any

from app.core.brand import ENV_PREFIX

CONTEXT_ENV = f"{ENV_PREFIX}_EXTENSION_CONTEXT"  # same name as app/extensions/core_runtime.py (tested)
UNAVAILABLE = "health data is not available"

logger = logging.getLogger("health_ext")


class HealthUnavailable(RuntimeError):
    """No context from the core, or collectors.db can't be read."""


def collectors_db_from_env(environ: Mapping[str, str] | None = None) -> str:
    text = (os.environ if environ is None else environ).get(CONTEXT_ENV)
    try:
        path = json.loads(text or "")["collectors_db"]
    except (ValueError, KeyError, TypeError) as e:
        raise HealthUnavailable(UNAVAILABLE) from e
    if not isinstance(path, str) or not path:
        raise HealthUnavailable(UNAVAILABLE)
    return path


def open_sources(collectors_db: str) -> Any:
    """`HealthSources` over the collectors file and this OS. Lazy imports keep a missing context cheap."""
    from pathlib import Path

    from sqlalchemy import create_engine

    from app.collectors import CollectorStore
    from app.core.health_sources import HealthSources
    from app.platform import current

    engine = create_engine(f"sqlite:///{Path(collectors_db).as_posix()}")
    return HealthSources(CollectorStore(engine), current())


def report(sources: Any) -> dict[str, Any]:
    from sqlalchemy.exc import SQLAlchemyError

    try:
        return sources.report()
    except SQLAlchemyError as e:
        logger.warning("health read failed: %s", type(e).__name__)
        raise HealthUnavailable(UNAVAILABLE) from e


def build_server(sources: Callable[[], Any]) -> Any:
    from mcp.server import MCPServer

    server = MCPServer("health")
    cache: list[Any] = []

    @server.tool()
    def health_report() -> dict[str, Any]:
        """The laptop's health now: overall status, CPU/RAM/disk/battery, the top CPU processes and findings (disk or
        memory over 90 %, a process hogging CPU for 5+ minutes, many startup apps, battery worn below 80 %), each
        with evidence and a fix. Read-only."""
        if not cache:
            cache.append(sources())
        return report(cache[0])

    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")  # stderr
    build_server(lambda: open_sources(collectors_db_from_env())).run()
