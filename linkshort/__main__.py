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
    # Keys subcommand
    k = sub.add_parser("keys", help="manage API keys")
    ks = k.add_subparsers(dest="action", required=True)
    ks_create = ks.add_parser("create", help="create a new key")
    ks_create.add_argument("name")
    ks_create.add_argument("--db", required=True)
    ks_list = ks.add_parser("list", help="list keys")
    ks_list.add_argument("--db", required=True)
    ks_revoke = ks.add_parser("revoke", help="revoke a key")
    ks_revoke.add_argument("name")
    ks_revoke.add_argument("--db", required=True)
    args = p.parse_args(argv)
    if args.command == "serve":
        base = args.base_url or f"http://{args.host}:{args.port}"
        with make_server(args.host, args.port, make_app(args.db, base)) as httpd:
            print(f"linkshort on http://{args.host}:{args.port} (db {args.db})", file=sys.stderr)
            httpd.serve_forever()
    elif args.command == "keys":
        from .db import connect
        conn = connect(args.db)
        if args.action == "create":
            import secrets, hashlib, datetime
            # Check name exists
            if conn.execute('SELECT 1 FROM keys WHERE name = ?', (args.name,)).fetchone():
                print(f"Key name '{args.name}' exists", file=sys.stderr)
                return 1
            raw = secrets.token_urlsafe(32)
            h = hashlib.sha256(raw.encode()).hexdigest()
            now = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
            conn.execute('INSERT INTO keys (name, hash, revoked, tokens, last_refill) VALUES (?,?,?,?,?)',
                         (args.name, h, 0, 10, now))
            print(raw)
        elif args.action == "list":
            rows = conn.execute('SELECT name, revoked FROM keys').fetchall()
            for r in rows:
                line = r['name']
                if r['revoked']:
                    line += " (revoked)"
                print(line)
        elif args.action == "revoke":
            conn.execute('UPDATE keys SET revoked = 1 WHERE name = ?', (args.name,))
            # No output
        conn.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
