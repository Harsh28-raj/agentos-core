"""The `agentos` command (installed by `pip install -e backend`, see pyproject.toml).

    agentos --version
    agentos serve [--host 127.0.0.1] [--port 10000] [--reload]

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
