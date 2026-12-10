import pytest

from linkshort.links import LinkError, validate_slug, validate_url


def test_create_and_get(client, auth_headers):
    r = client.post("/api/links", {"url": "https://example.se/x", "slug": "promo"}, headers=auth_headers)
    assert r.status == 201
    assert r.json["short_url"] == "https://go.test/promo"
    assert r.json["created_at"] == "2026-12-01T12:00:00+00:00"
    r = client.get("/api/links/promo")
    assert r.status == 200 and r.json["url"] == "https://example.se/x"


def test_random_slug(client, auth_headers):
    r = client.post("/api/links", {"url": "https://example.se/"}, headers=auth_headers)
    assert r.status == 201
    assert len(r.json["slug"]) == 7


def test_duplicate_slug_conflicts(client, auth_headers):
    client.post("/api/links", {"url": "https://a.se/", "slug": "same"}, headers=auth_headers)
    r = client.post("/api/links", {"url": "https://b.se/", "slug": "same"}, headers=auth_headers)
    assert r.status == 409


def test_redirect_counts_clicks(client, auth_headers):
    client.post("/api/links", {"url": "https://example.se/x", "slug": "promo"}, headers=auth_headers)
    for _ in range(3):
        r = client.get("/promo")
        assert r.status == 302 and r.headers["location"] == "https://example.se/x"
    assert client.get("/api/links/promo").json["clicks"] == 3


def test_unknown_slug_404(client):
    assert client.get("/nope").status == 404
    assert client.get("/api/links/nope").status == 404


def test_delete(client, auth_headers):
    client.post("/api/links", {"url": "https://example.se/x", "slug": "gone"}, headers=auth_headers)
    assert client.delete("/api/links/gone", headers=auth_headers).status == 204
    assert client.get("/gone").status == 404
    assert client.delete("/api/links/gone").status == 404


def test_list_newest_first(client, clock, auth_headers):
    from datetime import timedelta
    client.post("/api/links", {"url": "https://a.se/", "slug": "first"}, headers=auth_headers)
    clock.now += timedelta(minutes=1)
    client.post("/api/links", {"url": "https://b.se/", "slug": "second"}, headers=auth_headers)
    assert [l["slug"] for l in client.get("/api/links").json] == ["second", "first"]


@pytest.mark.parametrize("url", ["", "ftp://x.se/", "example.se", "javascript:alert(1)", 5])
def test_bad_urls(client, auth_headers, url):
    r = client.post("/api/links", {"url": url}, headers=auth_headers)
    assert r.status == 400 and "error" in r.json


def test_bad_body(client, auth_headers):
    r = client.request("POST", "/api/links", headers=auth_headers)
    assert r.status == 400


def test_validate_helpers():
    assert validate_url(" https://a.se ") == "https://a.se"
    assert validate_slug("ok-slug_1") == "ok-slug_1"
    with pytest.raises(LinkError):
        validate_slug("ab")
    with pytest.raises(LinkError):
        validate_slug("api")
