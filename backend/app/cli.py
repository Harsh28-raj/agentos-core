"""The `agentos` command (installed by `pip install -e backend`, see pyproject.toml).

    agentos --version
    agentos serve [--host 127.0.0.1] [--port 10000] [--reload]
    agentos token                          # desktop mode: print the local API token
    agentos keys set|delete <provider>     # store an LLM/API key in the OS keychain (prompted, never echoed)
    agentos keys list                      # which keys are stored (never their values)

Later releases add `agentos usage` (v0.2), `agentos init` and `agentos wipe` (v1.0) here.
"""
import argparse
import os
import sys
from importlib import metadata

DEFAULT_HOST = "127.0.0.1"  # local only by default; pass --host 0.0.0.0 to expose it deliberately


def version() -> str:
    try:
        return metadata.version("agentos")
    except metadata.PackageNotFoundError:  # running from a checkout without `pip install -e .`
        return "0.0.0+unknown"


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload, workers=1)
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentos", description="AgentOS: local-first multi-agent assistant")
    parser.add_argument("--version", action="version", version=f"agentos {version()}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    serve = sub.add_parser("serve", help="run the API server (the daemon)")
    serve.add_argument("--host", default=DEFAULT_HOST, help=f"interface to bind (default {DEFAULT_HOST})")
    serve.add_argument("--port", type=int, default=int(os.getenv("PORT", "10000")),
                       help="port (default $PORT or 10000)")
    serve.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    serve.set_defaults(func=_serve)

    token = sub.add_parser("token", help="print the local API token (desktop mode)")
    token.set_defaults(func=_token)

    keys = sub.add_parser("keys", help="manage API keys in the OS keychain")
    keys.add_argument("action", choices=["set", "delete", "list"])
    keys.add_argument("provider", nargs="?", default="", help="groq, tavily, openai or anthropic")
    keys.set_defaults(func=_keys)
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
