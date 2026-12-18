"""`orbavel doctor` (SPEC-P7.3): diagnostics that run without the daemon and print a fix for every problem.

Design reference: OpenJarvis `cli/doctor_cmd.py` (one result per check, checks in parallel, table or JSON); no code
copied. Never imports `app.core.config`: doctor must still run when desktop setup fails (e.g. no keychain), so
`default_env()` reads the environment and the `config.toml` defaults itself.

Output is meant to be pasted into a bug report: no secret values, no window titles, home folder shown as `~`.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from ipaddress import ip_address
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from app.core import brand
from app.platform import Platform, Unsupported
from app.platform.data_home import database_file

Status = Literal["ok", "warn", "fail"]
SUPPORTED_PYTHON = ((3, 11), (3, 14))  # [min, max)
DISK_FAIL_BYTES = 500 * 1024**2
DISK_WARN_BYTES = 2 * 1024**3
OLLAMA_TIMEOUT_S = 2.0
CHECK_TIMEOUT_S = 15.0
DATABASES = ("collectors.db", "search.db", "content.db")
LOCAL_HOSTS = {"localhost"}
_LABEL = {"ok": "[ok]  ", "warn": "[warn]", "fail": "[FAIL]"}


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    status: Status
    message: str
    fix: str | None = None


@dataclass(frozen=True)
class DoctorEnv:
    """Everything the checks read, injected so each check is testable with a fake platform and temp folders."""

    platform: Platform
    config_file: Path
    data_dir: Path
    database_url: str
    ollama_base_url: str
    extension_roots: Sequence[Any] = ()
    environ: dict[str, str] = field(default_factory=dict)
    http_ok: Callable[[str, float], bool] = lambda url, timeout: _http_ok(url, timeout)
    disk_free: Callable[[Path], int] = lambda path: shutil.disk_usage(path).free
    python_version: tuple[int, int, int] = tuple(sys.version_info[:3])  # type: ignore[assignment]


Check = Callable[[DoctorEnv], CheckResult]


# --- checks ---

def check_python(env: DoctorEnv) -> CheckResult:
    version = ".".join(map(str, env.python_version))
    low, high = SUPPORTED_PYTHON
    if low <= tuple(env.python_version[:2]) < high:
        return CheckResult("python", "ok", version)
    return CheckResult("python", "fail", f"{version} is not supported",
                       f"Use Python {low[0]}.{low[1]}-{high[0]}.{high[1] - 1}")


def check_data_folder(env: DoctorEnv) -> CheckResult:
    name = "data folder"
    if not env.data_dir.is_dir():
        return CheckResult(name, "fail", f"{env.data_dir} does not exist",
                           f"Start the app once, or create {env.data_dir}")
    try:
        with tempfile.NamedTemporaryFile(dir=env.data_dir, prefix=".doctor-"):
            pass
    except OSError as e:
        return CheckResult(name, "fail", f"{env.data_dir} is not writable ({e.strerror or e})",
                           "Check the folder's permissions")
    free = env.disk_free(env.data_dir)
    message = f"{env.data_dir} ({_gb(free)} free)"
    if free < DISK_FAIL_BYTES:
        return CheckResult(name, "fail", message, "Free up disk space: databases can't grow")
    if free < DISK_WARN_BYTES:
        return CheckResult(name, "warn", message, "Free up disk space soon")
    return CheckResult(name, "ok", message)


def check_data_folder_name(env: DoctorEnv) -> CheckResult:
    """After a product rename (SPEC-P7.4): is all data in one folder under the current name?"""
    name, used = "data folder name", env.data_dir.parent
    if others := [path for path in env.platform.data_homes() if path != used]:
        return CheckResult(name, "warn", f"{used} is used; {', '.join(map(str, others))} is not",
                           "Two data folders exist and are never merged. Delete the unused one once you don't need it")
    if used.name in brand.LEGACY_HOME_DIRNAMES:
        return CheckResult(name, "warn", f"{used} still has its old name",
                           f"Quit every copy of the app and start {brand.DISPLAY_NAME} again to move it (its log says "
                           "why, if it stays)")
    return CheckResult(name, "ok", used.name)


def check_config(env: DoctorEnv) -> CheckResult:
    import tomllib

    from app.core import settings_store

    if not env.config_file.exists():
        return CheckResult("config", "ok", f"{env.config_file} not created yet (defaults)")
    try:
        present = settings_store.values(env.config_file)
    except tomllib.TOMLDecodeError as e:
        return CheckResult("config", "fail", f"{env.config_file}: {e}", "Fix the line, or delete the file to reset")
    except (OSError, UnicodeDecodeError) as e:
        return CheckResult("config", "fail", f"{env.config_file} can't be read ({e})", "Check the file")
    bad = []
    for setting in settings_store.SETTINGS:
        if setting.key in present:
            try:
                setting.parse(present[setting.key])
            except settings_store.SettingError as e:
                bad.append(f"{setting.key}: {e}")
    if bad:
        return CheckResult("config", "warn", "; ".join(bad), "Fix these in Settings (the default is used meanwhile)")
    return CheckResult("config", "ok", str(env.config_file))


def check_keychain(env: DoctorEnv) -> CheckResult:
    from app.core.desktop import LOCAL_TOKEN_SECRET

    value = env.platform.get_secret(LOCAL_TOKEN_SECRET)
    if isinstance(value, Unsupported):
        return CheckResult("keychain", "fail", f"not available ({value.reason})",
                           "Desktop mode needs the OS keychain (Windows Credential Manager)")
    return CheckResult("keychain", "ok", "available")


def check_ai_keys(env: DoctorEnv) -> CheckResult:
    from app.core.desktop import KEYCHAIN_SECRETS, PROVIDERS

    by_secret = {secret: name for name, secret in KEYCHAIN_SECRETS.items()}
    present = []
    for provider, secret in PROVIDERS.items():
        in_env = bool(env.environ.get(by_secret.get(secret, "")))
        stored = env.platform.get_secret(secret)
        if in_env or (isinstance(stored, str) and stored):
            present.append(provider)
    message = "set: " + (", ".join(present) if present else "none")
    if "groq" not in present:
        return CheckResult("AI keys", "warn", message + " (chat is off without a Groq key)",
                           f"Run `{brand.NAME} keys set groq`, or add it in Settings")
    return CheckResult("AI keys", "ok", message)


def check_databases(env: DoctorEnv) -> CheckResult:
    files = [p for p in [_sqlite_path(env.database_url)] if p] + [env.data_dir / name for name in DATABASES]
    broken, missing, fine = [], [], []
    for path in files:
        if not path.exists():
            missing.append(path.name)
            continue
        if error := _sqlite_error(path):
            broken.append(f"{path.name}: {error}")
        else:
            fine.append(path.name)
    if broken:
        return CheckResult("databases", "fail", "; ".join(broken),
                           "Quit the app, move the broken file aside and start again (it is rebuilt or recreated)")
    message = f"readable: {', '.join(fine) or 'none'}" + (f"; not created yet: {', '.join(missing)}" if missing else "")
    return CheckResult("databases", "ok", message)


def check_migrations(env: DoctorEnv) -> CheckResult:
    path = _sqlite_path(env.database_url)
    if path is None:
        return CheckResult("migrations", "ok", "not a local SQLite database: checked by the server at start")
    if not path.exists():
        return CheckResult("migrations", "ok", "database not created yet (created at first start)")
    heads, known = _alembic_revisions()
    try:
        with _read_only(path) as conn:
            rows = conn.execute("SELECT version_num FROM alembic_version").fetchall()
    except sqlite3.Error:
        return CheckResult("migrations", "warn", "no migration record yet", "Start the app once: it migrates")
    current = {row[0] for row in rows}
    if current == heads:
        return CheckResult("migrations", "ok", f"up to date ({', '.join(sorted(current))})")
    if current - known:
        return CheckResult("migrations", "fail", f"database is at {', '.join(sorted(current))}, unknown to this version",
                           "The database is from a newer version: update the app")
    return CheckResult("migrations", "warn", f"at {', '.join(sorted(current)) or 'none'}, latest {', '.join(sorted(heads))}",
                       "Applied automatically at the next start")


def check_ollama(env: DoctorEnv) -> CheckResult:
    url = env.ollama_base_url.rstrip("/")
    if not _is_loopback(url):
        return CheckResult("Ollama", "ok", "remote address: not probed (doctor sends nothing off this machine)")
    if env.http_ok(f"{url}/api/tags", OLLAMA_TIMEOUT_S):
        return CheckResult("Ollama", "ok", f"running at {url}")
    return CheckResult("Ollama", "warn", f"not reachable at {url} (content search is keyword-only)",
                       "Optional: install Ollama and run `ollama pull nomic-embed-text` for search by meaning")


def check_extensions(env: DoctorEnv) -> CheckResult:
    from app.extensions import current_core_version, discover

    result = discover(list(env.extension_roots), core_version=current_core_version())
    builtin = sum(1 for ext in result.extensions if ext.builtin)
    message = f"{len(result.extensions)} found ({builtin} built-in)"
    if result.problems:
        problems = "; ".join(f"{p.id}: {p.reason}" for p in result.problems)
        return CheckResult("extensions", "warn", f"{message}; skipped {problems}",
                           "Fix or remove the folders named; the Extensions page shows the same")
    return CheckResult("extensions", "ok", message)


def check_os_features(env: DoctorEnv) -> CheckResult:
    probes = {"foreground window": env.platform.foreground_window, "idle time": env.platform.idle_seconds,
              "startup apps": env.platform.startup_apps}
    missing = [name for name, probe in probes.items() if isinstance(probe(), Unsupported)]  # values are discarded
    if missing:
        return CheckResult("OS features", "warn", f"not supported here: {', '.join(missing)}",
                           "Screen time and parts of Health stay empty on this OS for now")
    return CheckResult("OS features", "ok", "foreground window, idle time, startup apps")


CHECKS: tuple[Check, ...] = (check_python, check_data_folder, check_data_folder_name, check_config, check_keychain, check_ai_keys,
                             check_databases, check_migrations, check_ollama, check_extensions, check_os_features)


# --- running and output ---

def run_checks(checks: Sequence[Check], env: DoctorEnv, *, timeout_s: float = CHECK_TIMEOUT_S) -> list[CheckResult]:
    """All checks in parallel, results in the given order; one check failing or hanging never hides the others."""
    pool = ThreadPoolExecutor(max_workers=max(1, len(checks)), thread_name_prefix="doctor")
    try:
        futures = [pool.submit(check, env) for check in checks]
        results = []
        for check, future in zip(checks, futures, strict=True):
            name = _check_name(check)
            try:
                results.append(future.result(timeout=timeout_s))
            except FutureTimeout:
                results.append(CheckResult(name, "fail", f"did not finish in {timeout_s:g} s"))
            except Exception as e:  # noqa: BLE001 - a broken check is a result, not a crash
                results.append(CheckResult(name, "fail", f"check crashed: {type(e).__name__}: {e}"))
        return results
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def exit_code(results: Sequence[CheckResult]) -> int:
    return 1 if any(r.status == "fail" for r in results) else 0


def render_text(results: Sequence[CheckResult], home: Path | None = None) -> str:
    lines = []
    for r in results:
        lines.append(f"{_LABEL[r.status]} {r.name:12} {tidy_home(r.message, home)}")
        if r.fix and r.status != "ok":
            lines.append(f"{'':20}fix: {tidy_home(r.fix, home)}")
    fails, warns = (sum(1 for r in results if r.status == s) for s in ("fail", "warn"))
    lines.append(f"\n{fails} failed, {warns} warnings, {len(results) - fails - warns} ok")
    return "\n".join(lines)


def as_json(results: Sequence[CheckResult], home: Path | None = None) -> str:
    checks = [{**asdict(r), "message": tidy_home(r.message, home), "fix": tidy_home(r.fix, home) if r.fix else None}
              for r in results]
    return json.dumps({"ok": exit_code(results) == 0, "checks": checks}, indent=2)


def default_env(platform: Platform | None = None, environ: dict[str, str] | None = None) -> DoctorEnv:
    """The real environment: environment variables first, then `config.toml` defaults (as desktop mode reads them)."""
    from app.core.desktop import toml_defaults
    from app.extensions import default_roots
    from app.extensions.host import default_builtin_dir
    from app.platform import current

    platform = platform or current()
    environ = dict(os.environ if environ is None else environ)
    data_dir = platform.data_dir()
    try:
        defaults, _ = toml_defaults(platform.config_file())
    except Exception:  # noqa: BLE001 - a broken config.toml is reported by check_config
        defaults = {}
    setting = {**defaults, **environ}.get
    return DoctorEnv(
        platform=platform, config_file=platform.config_file(), data_dir=data_dir,
        database_url=setting("DATABASE_URL") or f"sqlite:///{database_file(data_dir).as_posix()}",
        ollama_base_url=setting("OLLAMA_BASE_URL") or "http://127.0.0.1:11434",
        extension_roots=default_roots(default_builtin_dir(), platform), environ=environ,
    )


# --- helpers ---

def _check_name(check: Check) -> str:
    return getattr(check, "__name__", "check").removeprefix("check_").replace("_", " ")


def _gb(n: int) -> str:
    return f"{n / 1024**3:.1f} GB"


def tidy_home(text: str, home: Path | None = None) -> str:
    """Shows the home folder as `~` (output people paste into bug reports; also used by `wipe`)."""
    home = home or Path.home()
    for form in {str(home), home.as_posix()}:
        text = text.replace(form, "~")
    return text


def _sqlite_path(url: str) -> Path | None:
    if not url.startswith("sqlite"):
        return None
    _, _, rest = url.partition(":///")
    rest = rest.split("?", 1)[0]
    return Path(rest) if rest and rest != ":memory:" else None


@contextmanager
def _read_only(path: Path) -> Iterator[sqlite3.Connection]:
    """Read-only, and closed on exit (sqlite3's own context manager only commits, which keeps the file open)."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2)
    try:
        yield conn
    finally:
        conn.close()


def _sqlite_error(path: Path) -> str | None:
    try:
        with _read_only(path) as conn:
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return None
    except sqlite3.Error as e:
        return str(e)


def _alembic_revisions() -> tuple[set[str], set[str]]:
    """(heads, every known revision) of the bundled migrations."""
    from alembic.script import ScriptDirectory

    from app.db.migrate import alembic_config

    scripts = ScriptDirectory.from_config(alembic_config())
    return set(scripts.get_heads()), {rev.revision for rev in scripts.walk_revisions()}


def _is_loopback(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host in LOCAL_HOSTS:
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _http_ok(url: str, timeout: float) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - loopback only, checked above
            return 200 <= response.status < 300
    except OSError:
        return False
