"""python -m linkshort serve --db links.db [--host 127.0.0.1] [--port 8000] [--base-url URL]"""

from __future__ import annotations

import argparse
import sys
from wsgiref.simple_server import make_server

from .app import make_app


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="linkshort")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="run the HTTP server")
    s.add_argument("--db", required=True)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--base-url")
    args = p.parse_args(argv)
    if args.command == "serve":
        base = args.base_url or f"http://{args.host}:{args.port}"
        with make_server(args.host, args.port, make_app(args.db, base)) as httpd:
            print(f"linkshort on http://{args.host}:{args.port} (db {args.db})", file=sys.stderr)
            httpd.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
