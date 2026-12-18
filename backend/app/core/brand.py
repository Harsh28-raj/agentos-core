"""The product name, in one place (D-31). Renamed from the working name "AgentOS" in P7.4b.

Everything user-facing reads from here: the CLI command, the ~/.<name>/ folder, the keychain service, environment
variable prefixes, the API title and messages. A rename = these constants (the old values move to the LEGACY_* ones) +
`name` and `[project.scripts]` in pyproject.toml (TOML can't read Python) + the import-package rename planned before
PyPI (D-24) + `packages/shared/src/brand.ts` + `identifier` in `apps/desktop/src-tauri/tauri.conf.json`
(= `APP_IDENTIFIER`, test-enforced) + `apps/desktop/src-tauri/src/brand.rs`. Every other place outside backend/app:
`python scripts/brand_places.py` (SPEC-P7.4).

The LEGACY_* names are how an existing install keeps its data (SPEC-P7.4 "Existing data"): they are read, moved or
deleted, never written.

NOT derived from here on purpose (stored data; changing them would orphan existing data):
- the checkpoint thread-key prefix `agentos_new:` (app/routers/chat.py, app/routers/system.py)
- the `ai_usage.source` value `agentos` (app/core/usage_sources.py)
- the desktop local user's email `local@agentos.desktop` (app/core/desktop.py)
- the browser storage key `agentos_thread_<user>` (frontend DashboardPage.tsx)
- the extension publisher identity (`FIRST_PARTY_PUBLISHER` below)
Also still literal because agent code is frozen until the create_agent evals: the "You are AgentOS" system prompt
(app/ai/prompts.py) and the code interpreter's temp-folder prefix.

Dependency-free on purpose: platform/ and the CLI import it before anything else.
"""

NAME = "orbavel"                  # CLI command, distribution name, ~/.<NAME>/, keychain service, DB file name
DISPLAY_NAME = "Orbavel"          # shown to people
ENV_PREFIX = "ORBAVEL"            # environment variables: <ENV_PREFIX>_MODE, ...
APP_IDENTIFIER = "dev.orbavel.desktop"  # the Tauri bundle identifier (tauri.conf.json; a test keeps them equal)
TAGLINE = "local-first multi-agent assistant"

LEGACY_NAMES: tuple[str, ...] = ("agentos",)  # old NAMEs: data folder, database file, keychain service, sandbox profile
LEGACY_ENV_PREFIXES: tuple[str, ...] = ("AGENTOS",)  # old variables keep working
LEGACY_APP_IDENTIFIERS: tuple[str, ...] = ("dev.agentos.desktop",)  # old WebView folders, removed by `wipe`

# Who signs the built-in and first-party extensions (manifest `publisher`, trusted_keys.json). A signing identity, not
# the product name: signatures cover it, so it stays when the product is renamed (D-47).
FIRST_PARTY_PUBLISHER = "agentos"

HOME_DIRNAME = f".{NAME}"
LEGACY_HOME_DIRNAMES = tuple(f".{name}" for name in LEGACY_NAMES)
KEYCHAIN_SERVICE = NAME
LEGACY_KEYCHAIN_SERVICES = LEGACY_NAMES


def env_names(suffix: str) -> list[str]:
    """`MODE` -> ["ORBAVEL_MODE", <legacy prefixes>...]: the current name first, old names as fallbacks."""
    return [f"{prefix}_{suffix}" for prefix in (ENV_PREFIX, *LEGACY_ENV_PREFIXES)]
