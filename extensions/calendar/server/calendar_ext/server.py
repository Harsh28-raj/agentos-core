"""Calendar MCP server (SPEC-P5.4b). Read-only.

Google credentials never reach this process: it asks the core host API (D-48) with the token the core gave it, and
the core checks the `calendar` permission. It never imports the app's config. Logs go to stderr.
"""
from __future__ import annotations

import logging
from typing import Any, Literal

from app.extensions.host_client import HostClient
from app.extensions.host_client import HostUnavailable as CalendarUnavailable

__all__ = ["AGENDA_PATH", "CalendarUnavailable", "HostClient", "agenda", "build_server", "main", "normalize_day"]

AGENDA_PATH = "/api/v1/ext-host/calendar/agenda"


def normalize_day(day: str) -> Literal["today", "tomorrow"]:
    return "tomorrow" if day == "tomorrow" else "today"


def agenda(client: HostClient, day: str) -> dict[str, Any]:
    return client.get(AGENDA_PATH, {"day": normalize_day(day)})


def build_server(client_factory=HostClient.from_env) -> Any:
    from mcp.server import MCPServer

    server = MCPServer("calendar")
    cache: list[HostClient] = []

    @server.tool()
    def calendar_agenda(day: Literal["today", "tomorrow"] = "today") -> dict[str, Any]:
        """The user's Google Calendar for today or tomorrow: events (title, start, end, all_day, location) and free
        slots of at least 30 minutes between 09:00 and 18:00 (from now for today). `connected: false` means Google
        is not connected: tell the user to connect it in Settings → Google. Read-only."""
        if not cache:
            cache.append(client_factory())
        return agenda(cache[0], day)

    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")  # stderr
    build_server().run()
