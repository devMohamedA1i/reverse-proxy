"""CLI for net-reverse-proxy."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from . import __version__
from .core import ReverseProxy


def build_parser():
    p = argparse.ArgumentParser(
        prog="net-reverse-proxy",
        description="Run a stdlib async reverse proxy (demo health check).",
    )
    p.add_argument("--routes", type=Path, default=None, help="routes JSON: [{prefix, upstream}]")
    p.add_argument("--check-health", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        routes = (
            json.loads(args.routes.read_text(encoding="utf-8"))
            if args.routes
            else [{"prefix": "/", "upstream": "127.0.0.1:9000"}]
        )
        if isinstance(routes, dict):
            routes = routes.get("routes", [])
        proxy = ReverseProxy(routes)
        if args.check_health:
            health = asyncio.run(proxy.check_health())
            print(json.dumps(health, indent=2) if args.json else health)
        else:
            print(
                json.dumps({"routes": routes})
                if args.json
                else f"proxy routes={routes} (demo mode; import ReverseProxy to serve)"
            )
        return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
