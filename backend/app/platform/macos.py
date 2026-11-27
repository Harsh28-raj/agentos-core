"""macOS (v1.2): launchd autostart, NSWorkspace foreground app, ioreg battery health, softwareupdate."""
from app.platform.base import Platform


class MacOSPlatform(Platform):
    name = "macos"
