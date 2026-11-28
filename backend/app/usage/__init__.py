"""AI usage tracker data (vision §6.2): one `ai_usage` table fed by every source.

- `store.sync_agentos()` copies AgentOS turns from `turn_metrics`.
- `claude_code.import_claude_code()` reads Claude Code's local session logs (desktop mode only, usage fields only, D-6).

Queries, budgets, the API endpoint and `agentos usage` build on this table.
"""
