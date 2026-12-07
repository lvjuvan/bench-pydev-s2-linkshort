"""The WSGI application."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Callable, Iterable

from .db import connect
from .links import LinkError, LinkRepo

Clock = Callable[[], datetime]
STATUS = {200: "200 OK", 201: "201 Created", 204: "204 No Content", 302: "302 Found",
          400: "400 Bad Request", 404: "404 Not Found", 405: "405 Method Not Allowed",
          409: "409 Conflict", 410: "410 Gone", 413: "413 Payload Too Large"}
MAX_BODY = 16 * 1024


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Response:
    def __init__(self, status: int, body: object = None, headers: list | None = None) -> None:
        self.status = status
        self.headers = list(headers or [])
        if body is None:
            self.body = b""
        else:
            self.body = json.dumps(body).encode()
            self.headers.append(("Content-Type", "application/json"))


def error(status: int, message: str) -> Response:
    return Response(status, {"error": message})


class App:
    def __init__(self, db_path: str, base_url: str, clock: Clock = utcnow) -> None:
        self.conn = connect(db_path)
        self.links = LinkRepo(self.conn)
        self.base_url = base_url
        self.clock = clock

    def __call__(self, environ: dict, start_response) -> Iterable[bytes]:
        try:
            resp = self.route(environ)
        except LinkError as e:
            resp = error(e.status, str(e))
        start_response(STATUS.get(resp.status, f"{resp.status} Unknown"),
                       resp.headers + [("Content-Length", str(len(resp.body)))])
        return [resp.body]

    def read_json(self, environ: dict) -> dict:
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY:
            raise LinkError("request body too large")
        raw = environ["wsgi.input"].read(length) if length else b""
        try:
            data = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            raise LinkError("body must be JSON")
        if not isinstance(data, dict):
            raise LinkError("body must be a JSON object")
        return data

    def route(self, environ: dict) -> Response:
        method = environ["REQUEST_METHOD"]
        path = environ.get("PATH_INFO", "/")
        parts = [p for p in path.split("/") if p]

        if parts == ["health"]:
            return Response(200, {"ok": True})
        if parts[:2] == ["api", "links"]:
            if len(parts) == 2:
                if method == "GET":
                    return Response(200, [l.as_dict(self.base_url) for l in self.links.all()])
                if method == "POST":
                    data = self.read_json(environ)
                    link = self.links.create(data.get("url"), data.get("slug"), self.clock())
                    return Response(201, link.as_dict(self.base_url))
                return error(405, "method not allowed")
            if len(parts) == 3:
                if method == "GET":
                    return Response(200, self.links.get(parts[2]).as_dict(self.base_url))
                if method == "DELETE":
                    self.links.delete(parts[2])
                    return Response(204)
                return error(405, "method not allowed")
            return error(404, "not found")
        if len(parts) == 1 and method in ("GET", "HEAD"):
            link = self.links.hit(parts[0])
            return Response(302, None, [("Location", link.url)])
        return error(404, "not found")


def make_app(db_path: str, base_url: str = "http://localhost:8000", clock: Clock = utcnow) -> App:
    return App(db_path, base_url, clock)
