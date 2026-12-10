import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from client import Client  # noqa: E402

from linkshort.app import make_app  # noqa: E402


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def client(tmp_path, clock):
    app = make_app(str(tmp_path / "links.db"), "https://go.test", clock)
    # create a test API key
    import secrets, hashlib, datetime
    token = secrets.token_urlsafe(32)
    h = hashlib.sha256(token.encode()).hexdigest()
    now = int(clock().timestamp())
    app.conn.execute('INSERT INTO keys (name, hash, revoked, tokens, last_refill) VALUES (?,?,?,?,?)',
                     ('testkey', h, 0, 100, now))
    app.conn.commit()
    app.test_token = token
    return Client(app)

@pytest.fixture
def auth_headers(client):
    return {"Authorization": f"Bearer {client.app.test_token}"}

