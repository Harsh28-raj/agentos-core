"""AgentOS glue for fast commands (SPEC-P6.3): the Start Menu app catalog (cached) and opening an app by id."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

from app.fast import AppCatalog, FastResult, parse
from app.platform import Platform, Unsupported

CATALOG_TTL_S = 600.0  # new installs show up within 10 minutes


class AppsUnsupported(RuntimeError):
    """This OS can't list or open installed apps yet."""


class FastCommands:
    def __init__(self, platform: Platform, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._platform, self._clock = platform, clock
        self._catalog: AppCatalog | None = None
        self._built_at = 0.0
        self._lock = threading.Lock()

    def catalog(self) -> AppCatalog | None:
        """None where the OS can't list apps (math still works)."""
        with self._lock:
            if self._catalog is None or self._clock() - self._built_at > CATALOG_TTL_S:
                paths = self._platform.start_menu_shortcuts()
                if isinstance(paths, Unsupported):
                    return None
                self._catalog, self._built_at = AppCatalog.from_paths(paths), self._clock()
            return self._catalog

    def parse(self, text: str) -> FastResult:
        return parse(text, self.catalog())

    def open_app(self, entry_id: str) -> str:
        """Opens the shortcut with this id; returns the app name. KeyError for an id not in the catalog."""
        catalog = self.catalog()
        if catalog is None:
            raise AppsUnsupported("Opening apps is not supported on this OS yet")
        entry = catalog.get(entry_id)
        if entry is None:
            raise KeyError(entry_id)
        result = self._platform.open_path(str(entry.path))
        if isinstance(result, Unsupported):
            raise AppsUnsupported(result.reason)
        return entry.name
