"""The product name, in one place (D-31). "AgentOS" is a working name: it changes before the public launch.

Everything user-facing reads from here: the CLI command, the ~/.<name>/ folder, the keychain service, environment
variable prefixes, the API title and messages. A rename = these constants + `name` and `[project.scripts]` in
pyproject.toml (TOML can't read Python) + the import-package rename planned before PyPI (D-24) + the frontend's
`src/brand.ts` + `identifier` in `apps/desktop/src-tauri/tauri.conf.json` (= `APP_IDENTIFIER`, test-enforced). Every other place
outside backend/app: `python scripts/brand_places.py` (SPEC-P7.4).

NOT derived from here on purpose (stored data; changing them would orphan existing data):
- the checkpoint thread-key prefix `agentos_new:` (app/routers/chat.py, app/routers/system.py)
- the `ai_usage.source` value `agentos` (app/core/usage_sources.py)
- the desktop local user's email `local@agentos.desktop` (app/core/desktop.py)
- the browser storage key `agentos_thread_<user>` (frontend DashboardPage.tsx)
Also still literal because agent code is frozen until the create_agent evals: the "You are AgentOS" system prompt
(app/ai/prompts.py) and the code interpreter's temp-folder prefix.

Dependency-free on purpose: platform/ and the CLI import it before anything else.
"""

NAME = "agentos"                  # CLI command, distribution name, ~/.<NAME>/, keychain service, DB file name
DISPLAY_NAME = "AgentOS"          # shown to people
ENV_PREFIX = "AGENTOS"            # environment variables: <ENV_PREFIX>_MODE, ...
LEGACY_ENV_PREFIXES: tuple[str, ...] = ()  # after a rename, add the old prefix here so old variables keep working

HOME_DIRNAME = f".{NAME}"
KEYCHAIN_SERVICE = NAME
TAGLINE = "local-first multi-agent assistant"
APP_IDENTIFIER = "dev.agentos.desktop"  # the Tauri bundle identifier (tauri.conf.json; a test keeps them equal)


def env_names(suffix: str) -> list[str]:
    """`MODE` -> ["AGENTOS_MODE", <legacy prefixes>...]: the current name first, old names as fallbacks."""
    return [f"{prefix}_{suffix}" for prefix in (ENV_PREFIX, *LEGACY_ENV_PREFIXES)]
