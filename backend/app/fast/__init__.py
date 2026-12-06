"""Fast commands without AI (SPEC-P6.3): arithmetic and opening installed apps. Self-contained (D-33): standard
library only; the host passes the Start Menu shortcut paths in."""
from __future__ import annotations

from .apps import AppCatalog, AppEntry, app_id
from .commands import FastResult, parse
from .math_expr import MathAnswer, evaluate, format_number

__all__ = ["AppCatalog", "AppEntry", "FastResult", "MathAnswer", "app_id", "evaluate", "format_number", "parse"]
