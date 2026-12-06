"""AI Usage MCP server (SPEC-P2.4). Read-only: it reports from the `ai_usage` table that the core keeps current.

Runs on the core runtime (D-46), so it reuses `app.usage` (the same reports as `GET /api/v1/usage/*` and the
`usage` CLI) but never imports the app's config: everything it needs comes in the core's JSON context, so no secret
is ever loaded into this process. Logs go to stderr; stdout is the MCP protocol.
"""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.brand import ENV_PREFIX
from app.usage import report, waste

CONTEXT_ENV = f"{ENV_PREFIX}_EXTENSION_CONTEXT"  # same name as app/extensions/core_runtime.py (tested)
UNAVAILABLE = "usage data is not available"

Period = Literal["day", "week", "month"]
Breakdown = Literal["source", "model", "project", "day"]

logger = logging.getLogger("ai_usage_ext")


class UsageUnavailable(RuntimeError):
    """No context from the core, or its database can't be read."""


@dataclass(frozen=True, slots=True)
class UsageContext:
    """The fields of the core's context this extension reads (app/core/extension_context.py)."""

    database_url: str
    user_id: str
    timezone: str = "UTC"
    source_labels: dict[str, str] = field(default_factory=dict)
    budgets: dict[str, float] = field(default_factory=dict)
    claude_code: bool = False

    @classmethod
    def from_json(cls, text: str) -> UsageContext:
        data = json.loads(text)
        return cls(
            database_url=str(data["database_url"]),
            user_id=str(data["user_id"]),
            timezone=str(data.get("timezone") or "UTC"),
            source_labels={str(k): str(v) for k, v in (data.get("source_labels") or {}).items()},
            budgets={str(k): float(v) for k, v in (data.get("usage_budgets") or {}).items()},
            claude_code=bool(data.get("claude_code")),
        )


def context_from_env(environ: Mapping[str, str] | None = None) -> UsageContext:
    text = (os.environ if environ is None else environ).get(CONTEXT_ENV)
    if not text:
        raise UsageUnavailable(UNAVAILABLE)
    try:
        return UsageContext.from_json(text)
    except (ValueError, KeyError, TypeError) as e:
        raise UsageUnavailable(UNAVAILABLE) from e


class UsageReports:
    """The two reports, over one engine. Pure reads: the core is the only writer (SPEC-P2.4)."""

    def __init__(self, context: UsageContext, engine: Engine | None = None) -> None:
        self._context = context
        self._sessions = sessionmaker(bind=engine or create_engine(context.database_url))

    def summary(self, period: Period = "week", by: Breakdown = "source") -> dict[str, Any]:
        def read(session: Session) -> dict[str, Any]:
            data = report.summary(session, self._context.user_id, period, by, timezone=self._context.timezone,
                                  budgets=self._context.budgets, source_labels=self._context.source_labels)
            return {**data, "claude_code": self._context.claude_code}
        return self._read(read)

    def waste(self, period: Period = "week") -> dict[str, Any]:
        def read(session: Session) -> dict[str, Any]:
            data = waste.detect_period(session, self._context.user_id, period, timezone=self._context.timezone,
                                       source_labels=self._context.source_labels)
            return {**data, "claude_code": self._context.claude_code}
        return self._read(read)

    def _read(self, query: Callable[[Session], dict[str, Any]]) -> dict[str, Any]:
        from sqlalchemy.exc import SQLAlchemyError

        try:
            with self._sessions() as session:
                return query(session)
        except SQLAlchemyError as e:
            logger.warning("usage read failed: %s", type(e).__name__)
            raise UsageUnavailable(UNAVAILABLE) from e


def build_server(reports: Callable[[], UsageReports]) -> Any:
    """The MCP server with both tools. `reports` is called on first use, so a missing context fails the tool call
    (a clear tool error) instead of the whole start."""
    from mcp.server import MCPServer  # the SDK import is the slow part of start-up; tests build the server lazily

    server = MCPServer("ai-usage")
    cache: list[UsageReports] = []

    def get() -> UsageReports:
        if not cache:
            cache.append(reports())
        return cache[0]

    @server.tool()
    def usage_summary(period: Period = "week", by: Breakdown = "source") -> dict[str, Any]:
        """AI spending for the current day, week or month: totals (cost, tokens, cache savings), budget status,
        forecast and a breakdown by source, model, project or day. Read-only."""
        return get().summary(period, by)

    @server.tool()
    def usage_waste(period: Period = "week") -> dict[str, Any]:
        """Where AI spend could be saved this day / week / month: each insight has evidence, tokens and dollars
        wasted and a suggested fix, most expensive first. Read-only."""
        return get().waste(period)

    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")  # stderr
    build_server(lambda: UsageReports(context_from_env())).run()
