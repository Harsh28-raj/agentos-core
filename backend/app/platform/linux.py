"""Linux (v1.3): systemd --user autostart, X11 foreground app (Wayland unsupported), /sys battery, PackageKit."""
from app.platform.base import Platform


class LinuxPlatform(Platform):
    name = "linux"
