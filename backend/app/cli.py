"""The `orbavel` command (D-31: the name comes from app/core/brand.py). Installed by `pip install -e backend`, see pyproject.toml).

    orbavel --version
    orbavel serve [--host 127.0.0.1] [--port 10000] [--reload] [--handshake] [--exit-with-parent]
    orbavel token                          # desktop mode: print the local API token
    orbavel keys set|delete <provider>     # store an LLM/API key in the OS keychain (prompted, never echoed)
    orbavel keys list                      # which keys are stored (never their values)
    orbavel usage [--period] [--by] [--waste] [--json]
    orbavel doctor [--json]                # diagnostics, works without the daemon (SPEC-P7.3)
    orbavel wipe [--yes] [--dry-run]       # delete all local data + keychain entries (SPEC-P7.2)
    orbavel ext-run <module>               # internal: a core-runtime built-in extension's server (D-46)

Later releases add `orbavel init` here.
"""
import argparse
import json
import os
import sys
from importlib import metadata

from app.core import brand

DEFAULT_HOST = "127.0.0.1"  # local only by default; pass --host 0.0.0.0 to expose it deliberately


def version() -> str:
    try:
        return metadata.version(brand.NAME)
    except metadata.PackageNotFoundError:  # running from a checkout without `pip install -e .`
        return "0.0.0+unknown"


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    os.environ["PORT"] = str(args.port)  # before the app loads: config.PORT is the host API's port (SPEC-P5.4b)

    if args.exit_with_parent and args.reload:
        print("error: --exit-with-parent can't be combined with --reload", file=sys.stderr)
        return 2
    if args.handshake and (code := _handshake(args.port)):
        return code
    if not args.exit_with_parent:
        uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload, workers=1)
        return 0
    from app.core.sidecar import watch_parent

    # Sidecar of the desktop shell (SPEC-P1.3): no access log (stdout is a pipe the shell only drains).
    server = uvicorn.Server(uvicorn.Config("app.main:app", host=args.host, port=args.port, workers=1,
                                           access_log=not args.handshake))
    watch_parent(sys.stdin.buffer, lambda: setattr(server, "should_exit", True))
    server.run()
    return 0


def _handshake(port: int) -> int:
    """Prints the one stdout line the desktop shell waits for (port + local token). Desktop mode only."""
    from app.core import config
    if not config.DESKTOP:
        print(f"error: --handshake needs desktop mode ({brand.env_names('MODE')[0]}=desktop)", file=sys.stderr)
        return 2
    from app.core.desktop import DesktopSetupError, local_token
    from app.core.sidecar import handshake_line
    try:
        print(handshake_line(port, local_token()), flush=True)
    except DesktopSetupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def _token(args: argparse.Namespace) -> int:
    from app.core.desktop import DesktopSetupError, local_token
    try:
        print(local_token())
    except DesktopSetupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def _keys(args: argparse.Namespace) -> int:
    from app.core.desktop import PROVIDERS
    from app.platform import Unsupported, current
    platform = current()
    if args.action == "list":
        for provider, secret in PROVIDERS.items():
            value = platform.get_secret(secret)
            state = "unavailable" if isinstance(value, Unsupported) else ("set" if value else "not set")
            print(f"{provider:10} {state}")
        return 0
    if args.provider not in PROVIDERS:
        print(f"error: unknown provider {args.provider!r} (choose from: {', '.join(PROVIDERS)})", file=sys.stderr)
        return 2
    secret = PROVIDERS[args.provider]
    if args.action == "delete":
        result = platform.delete_secret(secret)
    else:
        import getpass
        value = getpass.getpass(f"{args.provider} API key (input hidden): ").strip()
        if not value:
            print("error: empty key, nothing stored", file=sys.stderr)
            return 2
        result = platform.set_secret(secret, value)
    if result is not None:
        print(f"error: {result}", file=sys.stderr)
        return 1
    print(f"{args.provider} key {'deleted' if args.action == 'delete' else 'stored in the OS keychain'}.")
    return 0


def _usage(args: argparse.Namespace) -> int:
    """Reads the local desktop database directly, so it works without the server or UI running."""
    from app.core import config
    if not config.DESKTOP:
        print(f"error: `{brand.NAME} usage` reads the local desktop database; run it with {brand.ENV_PREFIX}_MODE=desktop. "
              "On a server, use GET /api/v1/usage/summary.", file=sys.stderr)
        return 2
    from app.core import usage_sources
    from app.core.local_user import local_user_id
    from app.db import postgres
    from app.db.migrate import migrate
    with postgres.sync_engine.begin() as conn:
        migrate(conn)
    with postgres.SyncSessionLocal() as session:
        user_id = local_user_id(session)
        usage_sources.refresh(session, user_id)
        if args.waste:
            data = usage_sources.waste_summary(session, user_id, args.period)
            print(json.dumps(data, indent=2) if args.json else usage_sources.format_waste_text(data))
            return 0
        data = usage_sources.summary(session, user_id, args.period, args.by)
    print(json.dumps(data, indent=2) if args.json else usage_sources.format_text(data))
    return 0


def _doctor(args: argparse.Namespace) -> int:
    """Checks the install without the daemon (SPEC-P7.3); exit code 1 only when a check fails."""
    from app import doctor

    env = doctor.default_env()
    results = doctor.run_checks(doctor.CHECKS, env)
    print(doctor.as_json(results) if args.json else doctor.render_text(results))
    return doctor.exit_code(results)


def _wipe(args: argparse.Namespace) -> int:
    """Deletes everything this app stored locally (SPEC-P7.2), after showing the plan and asking."""
    from app import wipe
    from app.doctor import tidy_home
    from app.extensions import current_core_version, default_roots, discover
    from app.extensions.host import default_builtin_dir
    from app.extensions.loader import EXTENSIONS_DIRNAME, ExtensionRoot
    from app.platform import current

    platform = current()
    homes = platform.data_homes()
    roots = default_roots(default_builtin_dir(), platform)
    roots += [root for root in (ExtensionRoot(home / EXTENSIONS_DIRNAME, builtin=False) for home in homes)
              if root not in roots]
    # Each folder on its own: the same extension in two data folders may declare different secrets.
    extensions = [ext for root in roots for ext in discover([root], core_version=current_core_version()).extensions]
    plan = wipe.plan(platform, extensions, wipe.stored_user_ids(homes))
    print("This deletes, for good:")
    for path in (*plan.homes, *plan.shell_dirs):
        print(f"  {tidy_home(str(path))}")
    print(f"  {len(plan.secrets)} keychain entries (API keys, the local token, Google, extension secrets)")
    if args.dry_run:
        print("Dry run: nothing deleted.")
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            print("error: no terminal to confirm in; pass --yes to wipe without asking", file=sys.stderr)
            return 2
        if input("Type wipe to continue: ").strip() != "wipe":
            print("Nothing deleted.")
            return 2
    try:
        report = wipe.execute(plan, platform)
    except wipe.AppRunning as e:
        print(f"error: {tidy_home(str(e))}. Quit {brand.DISPLAY_NAME} first (tray icon -> Quit), then run this again.",
              file=sys.stderr)
        return 1
    for item in report.removed:
        print(f"removed: {tidy_home(item)}")
    for item in report.failed:
        print(f"could not remove: {tidy_home(item)}", file=sys.stderr)
    return 1 if report.failed else 0


def _ext_run(args: argparse.Namespace) -> int:
    """Runs a core-runtime built-in's MCP server (D-46). The frozen sidecar has no `python -m`, so the supervisor
    starts `orbaveld ext-run <module>` and this puts the PYTHONPATH it set (the server root) on `sys.path` first."""
    import runpy

    for entry in reversed(os.environ.get("PYTHONPATH", "").split(os.pathsep)):
        if entry and entry not in sys.path:
            sys.path.insert(0, entry)
    runpy.run_module(args.module, run_name="__main__", alter_sys=True)
    return 0


def _code_run(args: argparse.Namespace) -> int:
    """Runs one approved script inside the code sandbox (SPEC-P3.4). The frozen sidecar has no `python`, so the
    sandbox starts `orbaveld code-run <script>`; nothing of the app is imported."""
    import runpy

    sys.argv = [args.script]
    runpy.run_path(args.script, run_name="__main__")
    return 0


def _ext_keygen(args: argparse.Namespace) -> int:
    """Creates a publisher key pair (SPEC-P3.2). The private key stays with the publisher, never in the repo."""
    from app.extensions.signing import generate_keypair, write_private_key

    pem, public = generate_keypair()
    try:
        write_private_key(args.private_key, pem)
    except FileExistsError:
        print(f"{args.private_key} already exists; not overwriting a key.", file=sys.stderr)
        return 1
    print(f"Private key written to {args.private_key}: keep it offline and out of the repository.")
    print("Public key (add it to app/extensions/trusted_keys.json under your publisher name):")
    print(public)
    return 0


def _ext_sign(args: argparse.Namespace) -> int:
    """Signs one release zip and prints the registry entry fields (SPEC-P3.2)."""
    from pathlib import Path

    from app.extensions.signing import ReleaseStatement, SignatureError, registry_fields, sha256_file, sign_statement

    try:
        statement = ReleaseStatement(args.id, args.version, args.publisher, sha256_file(args.archive))
        signature = sign_statement(statement, Path(args.key).read_bytes())
    except (SignatureError, OSError) as e:
        print(f"Cannot sign: {e}", file=sys.stderr)
        return 1
    print(json.dumps(registry_fields(statement, signature), indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=brand.NAME, description=f"{brand.DISPLAY_NAME}: {brand.TAGLINE}")
    parser.add_argument("--version", action="version", version=f"{brand.NAME} {version()}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    serve = sub.add_parser("serve", help="run the API server (the daemon)")
    serve.add_argument("--host", default=DEFAULT_HOST, help=f"interface to bind (default {DEFAULT_HOST})")
    serve.add_argument("--port", type=int, default=int(os.getenv("PORT", "10000")),
                       help="port (default $PORT or 10000)")
    serve.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    serve.add_argument("--handshake", action="store_true",
                       help="desktop shell sidecar: print one JSON line with the port and local token first")
    serve.add_argument("--exit-with-parent", action="store_true",
                       help="stop when stdin closes (the desktop shell that started this process is gone)")
    serve.set_defaults(func=_serve)

    token = sub.add_parser("token", help="print the local API token (desktop mode)")
    token.set_defaults(func=_token)

    keys = sub.add_parser("keys", help="manage API keys in the OS keychain")
    keys.add_argument("action", choices=["set", "delete", "list"])
    keys.add_argument("provider", nargs="?", default="", help="groq, tavily, openai or anthropic")
    keys.set_defaults(func=_keys)

    usage = sub.add_parser("usage", help=f"AI spending: {brand.DISPLAY_NAME} + Claude Code (desktop mode, works offline)")
    usage.add_argument("--period", choices=["day", "week", "month"], default="week", help="default: week")
    usage.add_argument("--by", choices=["source", "model", "project", "day"], default="source",
                       help="breakdown (default: source)")
    usage.add_argument("--waste", action="store_true", help="where you could save (waste insights) instead of totals")
    usage.add_argument("--json", action="store_true", help="machine-readable output")
    usage.set_defaults(func=_usage)

    doctor = sub.add_parser("doctor", help="check the install and print a fix for each problem")
    doctor.add_argument("--json", action="store_true", help="machine-readable output")
    doctor.set_defaults(func=_doctor)

    wipe = sub.add_parser("wipe", help="delete all local data and keychain entries (asks first)")
    wipe.add_argument("--yes", action="store_true", help="don't ask (for scripts and the uninstaller)")
    wipe.add_argument("--dry-run", action="store_true", help="only show what would be deleted")
    wipe.set_defaults(func=_wipe)

    ext_run = sub.add_parser("ext-run", help="internal: run a built-in extension's MCP server")
    ext_run.add_argument("module", help="the server module, e.g. ai_usage_ext")
    ext_run.set_defaults(func=_ext_run)
    code_run = sub.add_parser("code-run", help="internal: run one approved script inside the code sandbox")
    code_run.add_argument("script", help="the script file")
    code_run.set_defaults(func=_code_run)

    keygen = sub.add_parser("ext-keygen", help="publishers: create an extension signing key pair")
    keygen.add_argument("private_key", help="file to create for the private key (never overwritten)")
    keygen.set_defaults(func=_ext_keygen)

    sign = sub.add_parser("ext-sign", help="publishers: sign an extension release zip")
    sign.add_argument("archive", help="the release zip")
    sign.add_argument("--key", required=True, help="the private key file from ext-keygen")
    sign.add_argument("--id", required=True)
    sign.add_argument("--version", required=True)
    sign.add_argument("--publisher", required=True)
    sign.set_defaults(func=_ext_sign)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
