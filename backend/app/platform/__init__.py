"""OS-specific behaviour lives here, never in features: `from app.platform import current`."""
import sys
from functools import lru_cache

from app.platform.base import ForegroundWindow, Platform, Unsupported

__all__ = ["ForegroundWindow", "Platform", "Unsupported", "current", "for_os"]


def for_os(sys_platform: str) -> Platform:
    if sys_platform == "win32":
        from app.platform.windows import WindowsPlatform
        return WindowsPlatform()
    if sys_platform == "darwin":
        from app.platform.macos import MacOSPlatform
        return MacOSPlatform()
    if sys_platform.startswith("linux"):
        from app.platform.linux import LinuxPlatform
        return LinuxPlatform()
    return Platform()


@lru_cache(maxsize=1)
def current() -> Platform:
    return for_os(sys.platform)
