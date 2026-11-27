"""Windows (ships first: v0.3 autostart, startup apps, OS updates; v0.4 foreground app, battery health)."""
from app.platform.base import Platform


class WindowsPlatform(Platform):
    name = "windows"
