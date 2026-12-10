"""Link storage and validation, independent of HTTP."""

from __future__ import annotations

import re
import secrets
import sqlite3
import string
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

SLUG_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
ALPHABET = string.ascii_lowercase + string.digits
RESERVED = {"api", "static", "admin", "health"}


class LinkError(Exception):
    status = 400


class NotFound(LinkError):
    status = 404


class Conflict(LinkError):
    status = 409


@dataclass
class Link:
    slug: str
    url: str
    created_at: str
    clicks: int

    def as_dict(self, base_url: str) -> dict:
        return {"slug": self.slug, "url": self.url, "short_url": f"{base_url.rstrip('/')}/{self.slug}",
                "created_at": self.created_at, "clicks": self.clicks}


def validate_url(url: object) -> str:
    if not isinstance(url, str) or not url.strip():
        raise LinkError("url is required")
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise LinkError("url must be an absolute http(s) URL")
    if len(url) > 2048:
        raise LinkError("url is too long (max 2048)")
    return url


def validate_slug(slug: object) -> str:
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise LinkError("slug must be 3-32 letters, digits, '-' or '_'")
    if slug.lower() in RESERVED:
        raise LinkError(f"slug '{slug}' is reserved")
    return slug


def _row(row: sqlite3.Row) -> Link:
    return Link(row["slug"], row["url"], row["created_at"], row["clicks"])


class LinkRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def create(self, url: str, slug: str | None, now: datetime) -> Link:
        url = validate_url(url)
        if slug is None:
            slug = self._random_slug()
        else:
            slug = validate_slug(slug)
        created = now.isoformat(timespec="seconds")
        try:
            # Ensure slug is unique case‑insensitively
            if self.conn.execute("SELECT 1 FROM links WHERE slug = ? COLLATE NOCASE", (slug,)).fetchone() is not None:
                raise Conflict(f"slug '{slug}' is taken")
            self.conn.execute("INSERT INTO links (slug, url, created_at) VALUES (?, ?, ?)",
                              (slug, url, created))
        except sqlite3.IntegrityError:
            raise Conflict(f"slug '{slug}' is taken")
        return Link(slug, url, created, 0)

    def _random_slug(self) -> str:
        for _ in range(20):
            slug = "".join(secrets.choice(ALPHABET) for _ in range(7))
            # Ensure random slug does not clash case‑insensitively
            if self.conn.execute("SELECT 1 FROM links WHERE slug = ? COLLATE NOCASE", (slug,)).fetchone() is None:
                return slug
        raise LinkError("could not generate a free slug")

    def get(self, slug: str) -> Link:
        # Case‑insensitive lookup, preserving stored case
        row = self.conn.execute("SELECT * FROM links WHERE slug = ? COLLATE NOCASE", (slug,)).fetchone()
        if row is None:
            raise NotFound(f"no link '{slug}'")
        return _row(row)

    def all(self) -> list[Link]:
        rows = self.conn.execute("SELECT * FROM links ORDER BY created_at DESC, id DESC").fetchall()
        return [_row(r) for r in rows]

    def delete(self, slug: str) -> None:
        # Case‑insensitive delete, preserving stored case
        cur = self.conn.execute("DELETE FROM links WHERE slug = ? COLLATE NOCASE", (slug,))
        if cur.rowcount == 0:
            raise NotFound(f"no link '{slug}'")

    def hit(self, slug: str) -> Link:
        link = self.get(slug)
        self.conn.execute("UPDATE links SET clicks = clicks + 1 WHERE slug = ?", (link.slug,))
        link.clicks += 1
        return link
