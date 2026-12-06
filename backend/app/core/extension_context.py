"""The non-secret context a core-runtime built-in extension receives (D-46, SPEC-P2.4).

Built-ins such as AI Usage read the local database but must not load `config.toml`, `.env` or the keychain (the
core's AI key never reaches an extension process), so the core hands them exactly what they need as JSON.
"""
from __future__ import annotations

import json

from app.core import brand, config, usage_sources
from app.core.local_user import local_user_id
from app.core.search_paths import content_db_path, search_db_path
from app.db import postgres
from app.scheduler.lifespan import collectors_db_path


def build_context() -> str:
    """JSON for `<ENV_PREFIX>_EXTENSION_CONTEXT`. Blocking (creates the local user if needed): call it in a thread."""
    with postgres.SyncSessionLocal() as session:
        user_id = local_user_id(session)
    return json.dumps({
        "database_url": postgres.SYNC_URL,  # desktop mode: the local SQLite file
        "user_id": user_id,
        "timezone": config.DEFAULT_TIMEZONE,
        "display_name": brand.DISPLAY_NAME,
        "source_labels": usage_sources.SOURCE_LABELS,
        "usage_budgets": {"week": config.USAGE_BUDGET_WEEKLY_USD, "month": config.USAGE_BUDGET_MONTHLY_USD},
        "claude_code": usage_sources.claude_code_enabled(),
        "collectors_db": str(collectors_db_path()),
        "search_db": str(search_db_path()),  # SPEC-P4.5: the search extension reads both, never writes
        "content_db": str(content_db_path()),
        "ollama_base_url": config.OLLAMA_BASE_URL,
        "embedding_model": config.EMBEDDING_MODEL,
    })
