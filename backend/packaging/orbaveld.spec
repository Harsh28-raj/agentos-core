# PyInstaller spec for the desktop sidecar `orbaveld` (SPEC-P1.4). Build it with `python scripts/build_sidecar.py`
# from backend/ inside the build venv (packaging/requirements-build.txt); that script also copies and smoke-tests it.
# -*- mode: python -*-
import sys
from importlib.metadata import distributions
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

BACKEND = Path(SPECPATH).parent  # noqa: F821 (SPECPATH is injected by PyInstaller)
sys.path.insert(0, str(BACKEND))

from app.core import brand  # noqa: E402 (needs BACKEND on sys.path)
from scripts.build_sidecar import SIDECAR_NAME  # noqa: E402
from scripts.third_party_licenses import license_data  # noqa: E402

ENTRY = BACKEND / "packaging" / "orbaveld.py"


def source_files(folder: str, suffixes: tuple[str, ...]) -> list[tuple[str, str]]:
    """(file, destination folder) pairs for files read from disk at run time, without __pycache__."""
    root = BACKEND / folder
    return [(str(path), str(path.parent.relative_to(BACKEND)))
            for path in sorted(root.rglob("*"))
            if path.is_file() and path.suffix in suffixes and "__pycache__" not in path.parts]


def builtin_extensions() -> list[tuple[str, str]]:
    """The built-in extensions as plain files under `<bundle>/extensions/` (host.default_builtin_dir when frozen).
    Core-runtime built-ins (D-46) run from this source through `orbaveld ext-run`."""
    root = BACKEND.parent / "extensions"
    return [(str(path), str(Path("extensions") / path.parent.relative_to(root)))
            for path in sorted(root.rglob("*"))
            if path.is_file() and path.suffix in (".py", ".json", ".txt", ".js")
            and "__pycache__" not in path.parts and ".venv" not in path.parts]


# Alembic loads env.py and versions/*.py by file path (app/db/migrate.py), so they ship as source next to the code.
DATAS = [
    *builtin_extensions(),
    *source_files("app/db/migrations", (".py", ".mako")),
    (str(BACKEND / "app" / "usage" / "pricing.json"), "app/usage"),
    (str(BACKEND / "app" / "extensions" / "trusted_keys.json"), "app/extensions"),  # publisher keys (SPEC-P3.2)
    (str(BACKEND.parent / "LICENSE"), "licenses"),
    (str(BACKEND.parent / "NOTICE"), "licenses"),
    *copy_metadata(brand.NAME),  # `orbavel --version` reads the installed distribution
]

# Imported by name at run time, invisible to PyInstaller's analysis: "app.main:app" (uvicorn), the routers and
# tools the app wires lazily, and what the migration files import.
HIDDEN_IMPORTS = [
    *collect_submodules("app"),
    *collect_submodules("alembic.ddl"),
    *collect_submodules("mcp.server"),  # built-in extension servers import the MCP server SDK (D-46)
    "alembic.runtime.migration",
    "aiosqlite",
    "sqlalchemy.dialects.sqlite.aiosqlite",
    "sqlalchemy.dialects.sqlite.pysqlite",
]

# Never shipped: dev/test tools, GUI toolkits, pywin32 parts with LGPL or bundled third-party code
# (docs/REFERENCES.md red flag 5), and the server-mode Postgres/Redis stack (desktop mode is SQLite only, SPEC-000;
# the app imports these lazily inside server-only branches).
EXCLUDES = [
    "pytest", "_pytest", "ruff", "PyInstaller",
    "tkinter", "_tkinter", "IPython", "matplotlib",
    "adodbapi", "pythonwin", "isapi", "win32ui", "win32uiole", "dde",
    "asyncpg", "psycopg", "psycopg_binary", "psycopg_pool", "pgvector", "langchain_postgres",
    "redis", "redisvl", "langgraph.checkpoint.postgres", "langgraph.checkpoint.redis",
]

# googleapiclient ships discovery documents for every Google API (~110 MB); the app builds only these
# (app/ai/tools/google_auth.py, static discovery).
GOOGLE_DISCOVERY_DIR = "googleapiclient/discovery_cache/documents/"
GOOGLE_APIS_USED = ("gmail.v1.json", "calendar.v3.json")


def is_unused_google_api(destination: str) -> bool:
    path = destination.replace("\\", "/")
    return path.startswith(GOOGLE_DISCOVERY_DIR) and path.removeprefix(GOOGLE_DISCOVERY_DIR) not in GOOGLE_APIS_USED


a = Analysis(  # noqa: F821 (PyInstaller spec globals)
    [str(ENTRY)],
    pathex=[str(BACKEND)],
    datas=DATAS,
    hiddenimports=HIDDEN_IMPORTS,
    excludes=EXCLUDES,
    noarchive=False,
)
a.datas = [entry for entry in a.datas if not is_unused_google_api(entry[0])]
third_party = [dist for dist in distributions() if dist.name != brand.NAME]
a.datas += license_data(third_party, [entry[1] for toc in (a.pure, a.binaries, a.datas) for entry in toc],
                        Path(workpath), EXCLUDES)  # noqa: F821 (injected by PyInstaller)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=SIDECAR_NAME,
    console=True,  # stdio are the shell's pipes (handshake, --exit-with-parent); the shell hides the window
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name=SIDECAR_NAME, upx=False)  # noqa: F821
