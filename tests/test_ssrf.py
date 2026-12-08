from __future__ import annotations

import socket

import pytest

from app import fetch
from app.fetch import FetchError, FetchResult, safe_get, validate_url


def public_resolver(host: str, port: int):
    return [(socket.AF_INET, "93.184.216.34")]


def private_resolver(host: str, port: int):
    return [(socket.AF_INET, "10.0.0.5")]


@pytest.mark.parametrize(
    "url,code",
    [
        ("http://127.0.0.1/", "blocked_ip"),
        ("http://10.0.0.1/", "blocked_ip"),
        ("http://192.168.1.1/", "blocked_ip"),
        ("http://169.254.169.254/latest/meta-data/", "blocked_ip"),
        ("http://[::1]/", "blocked_ip"),
        ("http://localhost/", "blocked_host"),
        ("http://metadata.google.internal/", "blocked_host"),
        ("file:///etc/passwd", "blocked_scheme"),
        ("ftp://example.com/", "blocked_scheme"),
        ("http://user:pass@example.com/", "blocked_credentials"),
        ("http://example.com:22/", "blocked_port"),
        ("", "invalid_url"),
        ("http://", "invalid_url"),
    ],
)
def test_blocks_unsafe_targets(url, code):
    with pytest.raises(FetchError) as exc:
        validate_url(url, allowed_ports=(80, 443))
    assert exc.value.code == code


def test_blocks_hostname_resolving_to_private_ip():
    with pytest.raises(FetchError) as exc:
        validate_url("https://evil.example/", resolver=private_resolver)
    assert exc.value.code == "blocked_ip"
    assert "10.0.0.5" in str(exc.value)


def test_accepts_public_hostname_and_pins_ip():
    target = validate_url("https://example.com/path?a=1", resolver=public_resolver)
    assert target.ip == "93.184.216.34"
    assert target.host == "example.com"
    assert target.port == 443
    assert target.host_header == "example.com"
    assert target.path == "/path?a=1"


def test_custom_port_host_header():
    target = validate_url("https://example.com:443/a", resolver=public_resolver)
    assert target.host_header == "example.com"


def test_ipv6_literal_gets_bracketed_host_header():
    target = validate_url("http://[2606:4700:4700::1111]/x")
    assert target.host_header == "[2606:4700:4700::1111]"
    assert target.ip == "2606:4700:4700::1111"


def test_rejects_bad_dns_answer(monkeypatch):
    def boom(host, port):
        raise socket.gaierror("nope")

    with pytest.raises(FetchError) as exc:
        validate_url("https://example.com/", resolver=boom)
    assert exc.value.code == "dns_error"


def test_redirect_hop_is_revalidated(monkeypatch, settings):
    def fake_request(target, *, timeout, max_bytes, user_agent, accept="*/*"):
        return FetchResult(
            url=target.url,
            status=302,
            headers={"location": "http://127.0.0.1/admin"},
            body=b"",
        )

    monkeypatch.setattr(fetch, "_request_once", fake_request)
    with pytest.raises(FetchError) as exc:
        safe_get("https://example.com/", settings=settings, resolver=public_resolver)
    assert exc.value.code == "blocked_ip"


def test_too_many_redirects(monkeypatch, settings):
    def fake_request(target, *, timeout, max_bytes, user_agent, accept="*/*"):
        return FetchResult(
            url=target.url,
            status=302,
            headers={"location": "https://example.com/loop"},
            body=b"",
        )

    monkeypatch.setattr(fetch, "_request_once", fake_request)
    with pytest.raises(FetchError) as exc:
        safe_get("https://example.com/", settings=settings, resolver=public_resolver)
    assert exc.value.code == "too_many_redirects"


def test_response_size_limit(monkeypatch, settings):
    import http.client

    class FakeResponse:
        status = 200

        def getheaders(self):
            return [("content-type", "text/plain")]

        def read(self, size=-1):
            return b"x" * 4096

    class FakeConnection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return FakeResponse()

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", FakeConnection)
    tiny = fetch.Settings(
        **{
            **settings.__dict__,
            "fetch_max_bytes": 1000,
        }
    )
    with pytest.raises(FetchError) as exc:
        safe_get("http://example.com/", settings=tiny, resolver=public_resolver)
    assert exc.value.code == "too_large"
