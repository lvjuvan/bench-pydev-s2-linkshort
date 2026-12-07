"""A minimal WSGI test client (no third-party dependencies)."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass


@dataclass
class Result:
    status: int
    headers: dict
    body: bytes

    @property
    def json(self):
        return json.loads(self.body)


class Client:
    def __init__(self, app) -> None:
        self.app = app

    def request(self, method: str, path: str, body=None, headers: dict | None = None) -> Result:
        raw = json.dumps(body).encode() if body is not None else b""
        path, _, query = path.partition("?")
        environ = {
            "REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query,
            "CONTENT_LENGTH": str(len(raw)), "CONTENT_TYPE": "application/json",
            "wsgi.input": io.BytesIO(raw), "SERVER_NAME": "test", "SERVER_PORT": "80",
            "wsgi.url_scheme": "http",
        }
        for k, v in (headers or {}).items():
            environ["HTTP_" + k.upper().replace("-", "_")] = v
        captured = {}

        def start_response(status, hdrs, exc_info=None):
            captured["status"] = int(status.split()[0])
            captured["headers"] = {k.lower(): v for k, v in hdrs}

        body_out = b"".join(self.app(environ, start_response))
        return Result(captured["status"], captured["headers"], body_out)

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, body, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)
