# linkshort

A small URL shortener for internal use: a WSGI app on SQLite, standard library only.

```sh
python -m linkshort serve --db links.db --port 8000 --base-url https://go.example.se
curl -X POST localhost:8000/api/links -H 'Content-Type: application/json' \
     -d '{"url": "https://example.se/a/very/long/path", "slug": "promo"}'
curl -i localhost:8000/promo        # 302 to the long URL
```

## API

| Method | Path | |
|---|---|---|
| POST | `/api/links` | `{"url": ..., "slug": optional}` → 201 `{"slug", "url", "short_url", "created_at", "clicks"}`; 409 if the slug is taken |
| GET | `/api/links` | every link, newest first |
| GET | `/api/links/<slug>` | one link |
| DELETE | `/api/links/<slug>` | 204 |
| GET | `/<slug>` | 302 redirect, counts a click |

Errors are JSON: `{"error": "..."}` with a 4xx status.

Slugs: 3–32 characters, letters, digits, `-` and `_`. Without a slug, a random
7-character one is generated.

## Development

```sh
pip install -e ".[test]"
pytest
```

`make_app(db_path, base_url, clock=...)` takes a clock (a function returning an aware
UTC `datetime`) so tests can control time.
