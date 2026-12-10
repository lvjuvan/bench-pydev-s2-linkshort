import pytest

from linkshort.links import LinkError, validate_slug, validate_url


def test_create_and_get(client):
    r = client.post("/api/links", {"url": "https://example.se/x", "slug": "promo"})
    assert r.status == 201
    assert r.json["short_url"] == "https://go.test/promo"
    assert r.json["created_at"] == "2026-12-01T12:00:00+00:00"
    r = client.get("/api/links/promo")
    assert r.status == 200 and r.json["url"] == "https://example.se/x"


def test_random_slug(client):
    r = client.post("/api/links", {"url": "https://example.se/"})
    assert r.status == 201
    assert len(r.json["slug"]) == 7


def test_duplicate_slug_conflicts(client):
    client.post("/api/links", {"url": "https://a.se/", "slug": "same"})
    r = client.post("/api/links", {"url": "https://b.se/", "slug": "same"})
    assert r.status == 409


def test_redirect_counts_clicks(client):
    client.post("/api/links", {"url": "https://example.se/x", "slug": "promo"})
    for _ in range(3):
        r = client.get("/promo")
        assert r.status == 302 and r.headers["location"] == "https://example.se/x"
    assert client.get("/api/links/promo").json["clicks"] == 3


def test_unknown_slug_404(client):
    assert client.get("/nope").status == 404
    assert client.get("/api/links/nope").status == 404


def test_delete(client):
    client.post("/api/links", {"url": "https://example.se/x", "slug": "gone"})
    assert client.delete("/api/links/gone").status == 204
    assert client.get("/gone").status == 404
    assert client.delete("/api/links/gone").status == 404


def test_list_newest_first(client, clock):
    from datetime import timedelta
    client.post("/api/links", {"url": "https://a.se/", "slug": "first"})
    clock.now += timedelta(minutes=1)
    client.post("/api/links", {"url": "https://b.se/", "slug": "second"})
    assert [l["slug"] for l in client.get("/api/links").json] == ["second", "first"]


@pytest.mark.parametrize("url", ["", "ftp://x.se/", "example.se", "javascript:alert(1)", 5])
def test_bad_urls(client, url):
    r = client.post("/api/links", {"url": url})
    assert r.status == 400 and "error" in r.json


def test_bad_body(client):
    r = client.request("POST", "/api/links")
    assert r.status == 400
def test_validate_helpers():
    assert validate_url(" https://a.se ") == "https://a.se"
    assert validate_slug("ok-slug_1") == "ok-slug_1"
    with pytest.raises(LinkError):
        validate_slug("ab")
    with pytest.raises(LinkError):
        validate_slug("api")

def test_invalid_slug_characters(client):
    r = client.post("/api/links", {"url": "https://example.se/", "slug": "promo/2026"})
    assert r.status == 400
    r = client.post("/api/links", {"url": "https://example.se/", "slug": "a b c"})
    assert r.status == 400
    r = client.post("/api/links", {"url": "https://example.se/", "slug": "xyz!"})
    assert r.status == 400

def test_slug_case_insensitivity(client):
    r = client.post("/api/links", {"url": "https://example.se/", "slug": "promo"})
    assert r.status == 201
    r2 = client.post("/api/links", {"url": "https://example.se/", "slug": "PROMO"})
    assert r2.status == 409
    r3 = client.get("/api/links/Promo")
    assert r3.status == 200 and r3.json["slug"] == "promo"
    r4 = client.get("/PROMO")
    assert r4.status == 302 and r4.headers["location"] == "https://example.se/"
    assert client.delete("/api/links/PrOmO").status == 204
    assert client.get("/promo").status == 404