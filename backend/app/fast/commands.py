"""What the palette can answer without a model (SPEC-P6.3): math and apps; everything else goes to the agent."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .apps import AppCatalog, AppEntry
from .math_expr import MathAnswer, evaluate

_OPEN = re.compile(r"^(?:open|launch|start|run)\s+(.+)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class FastResult:
    math: MathAnswer | None = None
    apps: list[AppEntry] = field(default_factory=list)


def parse(text: str, catalog: AppCatalog | None) -> FastResult:
    text = text.strip()
    if not text:
        return FastResult()
    explicit = _OPEN.match(text)
    if explicit:
        return FastResult(apps=catalog.match(explicit.group(1)) if catalog else [])
    return FastResult(math=evaluate(text), apps=catalog.match(text) if catalog else [])
