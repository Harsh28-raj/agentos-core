"""AgentOS glue for fast commands (SPEC-P6.3): the Start Menu app catalog (cached) and opening an app by id."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

from app.fast import AppCatalog, FastResult, parse
from app.platform import Platform, Unsupported

CATALOG_TTL_S = 600.0  # new installs show up within 10 minutes


def _in_thread(task: Callable[[], object]) -> None:
    threading.Thread(target=task, name="app-catalog", daemon=True).start()


class AppsUnsupported(RuntimeError):
    """This OS can't list or open installed apps yet."""


class FastCommands:
    """Listing the apps takes seconds (the Store apps come from PowerShell), so it runs at app start (`warm`) and a stale
    list keeps answering while a fresh one is built in the background; only a palette opened before the first list is
    ready waits for it."""

    def __init__(self, platform: Platform, *, clock: Callable[[], float] = time.monotonic,
                 spawn: Callable[[Callable[[], object]], None] = _in_thread) -> None:
        self._platform, self._clock, self._spawn = platform, clock, spawn
        self._catalog: AppCatalog | None = None
        self._built_at = 0.0
        self._refreshing = False
        self._lock = threading.Lock()  # guards the fields above
        self._build_lock = threading.Lock()  # one listing at a time

    def warm(self) -> None:
        """Lists the apps in the background now, so the first palette keystroke doesn't wait."""
        self._spawn(self._build)

    def catalog(self) -> AppCatalog | None:
        """None where the OS can't list apps (math still works)."""
        with self._lock:
            cached = self._catalog
            refresh = cached is not None and not self._refreshing and self._clock() - self._built_at > CATALOG_TTL_S
            self._refreshing = self._refreshing or refresh
        if refresh:
            self._spawn(self._build)
        return cached if cached is not None else self._build()

    def parse(self, text: str) -> FastResult:
        return parse(text, self.catalog())

    def open_app(self, entry_id: str) -> str:
        """Opens the app with this id; returns its name. KeyError for an id not in the catalog."""
        catalog = self.catalog()
        if catalog is None:
            raise AppsUnsupported("Opening apps is not supported on this OS yet")
        entry = catalog.get(entry_id)
        if entry is None:
            raise KeyError(entry_id)
        result = (self._platform.open_packaged_app(entry.aumid) if entry.aumid
                  else self._platform.open_path(str(entry.path)))
        if isinstance(result, Unsupported):
            raise AppsUnsupported(result.reason)
        return entry.name

    def _build(self) -> AppCatalog | None:
        with self._build_lock:
            try:
                with self._lock:
                    if self._catalog is not None and self._clock() - self._built_at <= CATALOG_TTL_S:
                        return self._catalog  # built while this call waited for the lock
                catalog = self._list()
                if catalog is not None:
                    with self._lock:
                        self._catalog, self._built_at = catalog, self._clock()
                return catalog if catalog is not None else self._catalog
            finally:
                with self._lock:
                    self._refreshing = False

    def _list(self) -> AppCatalog | None:
        paths = self._platform.start_menu_shortcuts()
        if isinstance(paths, Unsupported):
            return None
        packaged = self._platform.packaged_apps()
        return AppCatalog.from_paths(paths, [] if isinstance(packaged, Unsupported) else packaged)
