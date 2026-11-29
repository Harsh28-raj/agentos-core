"""AI usage tracker (vision §6.2): one `ai_usage` table, the Claude Code importer, reports and pricing.

Self-contained package (D-33), published on its own after v1.0: it imports only itself, the standard library and
SQLAlchemy (tests/test_package_boundaries.py enforces this). The host app plugs it in:
- `models.metadata` holds its tables (the app merges it into its migrations);
- `claude_code.import_claude_code(session, user_id, root)` and `store.upsert()` add usage;
- `report.summary(..., timezone=, budgets=, source_labels=)` and `report.format_text()` read it back;
- `pricing.call_cost()` prices a model call.
AgentOS's own glue (its chat-turn source, desktop-only rule, settings) is app/core/usage_sources.py.
"""
