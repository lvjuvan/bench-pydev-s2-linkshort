"""Link storage and validation, independent of HTTP."""

from __future__ import annotations

import re
import secrets
import sqlite3
import string
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

SLUG_RE = re.compile(r"[A-Za-z0-9_-]{3,32}")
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
    owner: str | None = None

    def as_dict(self, base_url: str) -> dict:
        d = {"slug": self.slug, "url": self.url, "short_url": f"{base_url.rstrip('/')}/{self.slug}",
                "created_at": self.created_at, "clicks": self.clicks}
        if self.owner is not None:
            d["owner"] = self.owner
        return d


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
    owner = row["owner"] if "owner" in row.keys() else None
    return Link(row["slug"], row["url"], row["created_at"], row["clicks"], owner)


class LinkRepo:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def create(self, url: str, slug: str | None, now: datetime, owner: str | None = None) -> Link:
        url = validate_url(url)
        if slug is None or slug == "":
            slug = self._random_slug()
        else:
            slug = validate_slug(slug)
        created = now.isoformat(timespec="seconds")
        try:
            cols = "slug, url, created_at"
            vals = [slug, url, created]
            if owner is not None:
                cols += ", owner"
                vals.append(owner)
            placeholders = ", ".join(["?" for _ in vals])
            self.conn.execute(f"INSERT INTO links ({cols}) VALUES ({placeholders})", tuple(vals))
        except sqlite3.IntegrityError:
            raise Conflict(f"slug '{slug}' is taken")
        return Link(slug, url, created, 0, owner)

    def _random_slug(self) -> str:
        for _ in range(20):
            slug = "".join(secrets.choice(ALPHABET) for _ in range(7))
            if self.conn.execute("SELECT 1 FROM links WHERE slug = ?", (slug,)).fetchone() is None:
                return slug
        raise LinkError("could not generate a free slug")

    def get(self, slug: str) -> Link:
        row = self.conn.execute("SELECT * FROM links WHERE slug = ?", (slug,)).fetchone()
        if row is None:
            raise NotFound(f"no link '{slug}'")
        return _row(row)

    def all(self) -> list[Link]:
        rows = self.conn.execute("SELECT * FROM links ORDER BY created_at DESC, id DESC").fetchall()
        return [_row(r) for r in rows]

    def delete(self, slug: str) -> None:
        cur = self.conn.execute("DELETE FROM links WHERE slug = ?", (slug,))
        if cur.rowcount == 0:
            raise NotFound(f"no link '{slug}'")

    def hit(self, slug: str) -> Link:
        link = self.get(slug)
        self.conn.execute("UPDATE links SET clicks = clicks + 1 WHERE slug = ?", (link.slug,))
        link.clicks += 1
        return link
