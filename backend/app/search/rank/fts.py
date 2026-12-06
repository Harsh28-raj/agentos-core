"""Safe FTS5 MATCH expressions from free text (SPEC-P4.3).

``quote_fts`` is ported from OpenJarvis ``src/openjarvis/connectors/hybrid_search.py`` (``_quote_fts``), commit
2e3203b, Apache-2.0. Copyright 2025 The OpenJarvis Authors; see NOTICE.
"""
from __future__ import annotations

MAX_TERMS = 16  # a pasted paragraph must not become a huge OR query


def quote_fts(query: str) -> str:
    """Each whitespace token quoted (so `-`, `:`, `*`, `NEAR` are plain text) and OR-ed; "" for an empty query."""
    tokens = [t.replace('"', "") for t in query.split()]
    tokens = [t for t in tokens if t][:MAX_TERMS]
    return " OR ".join(f'"{t}"' for t in tokens)
