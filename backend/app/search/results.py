"""One JSON shape per search result, shared by the API and the `search` extension (SPEC-P4.5)."""
from __future__ import annotations

import os
from typing import Any

from .query import SearchResult
from .rank.hybrid import ContentHit


def file_result_dict(result: SearchResult) -> dict[str, Any]:
    return {
        "path": result.path, "name": result.name, "folder": os.path.dirname(result.path), "ext": result.ext,
        "is_dir": result.is_dir, "size": result.size, "modified": result.modified,
        "highlights": [list(span) for span in result.highlights],
    }


def content_hit_dict(hit: ContentHit) -> dict[str, Any]:
    return {
        "path": hit.path, "name": os.path.basename(hit.path), "folder": os.path.dirname(hit.path),
        "snippet": hit.snippet, "score": round(hit.score, 6), "matched_by": list(hit.matched_by),
    }
