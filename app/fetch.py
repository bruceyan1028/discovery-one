"""SSRF-safe HTTP fetching.

The onboarding agent accepts user-supplied URLs, so every outbound request in
this project goes through this module. Design rules:

- only http/https, only allow-listed ports (default 80/443);
- reject credentials in the URL;
- resolve DNS once, require *every* resolved address to be globally routable;
- pin the connection to the validated IP (no second DNS lookup);
- verify TLS against the original hostname (SNI stays the hostname);
- re-validate every redirect hop;
- cap response size and total redirects;
- no login, no captcha solving, no proxy tricks.

The module uses only the standard library so the security-critical path has no
third-party surface.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urljoin, urlsplit

from .config import Settings, get_settings

REDIRECT_STATUSES = {301, 302, 303, 307, 308}
BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata",
    "metadata.google.internal",
    "instance-data",
    "instance-data.ec2.internal",
}


class FetchError(RuntimeError):
    """A fetch failed for a reason that is safe to report to the user."""

    def __init__(self, code: str, message: str, *, url: str = "", status: int = 0):
        super().__init__(message)
        self.code = code
        self.url = url
        self.status = status


@dataclass
class Target:
    url: str
    scheme: str
    host: str
    port: int
    ip: str
    host_header: str
    path: str


@dataclass
class FetchResult:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes
    content_type: str = ""
    redirects: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        charset = "utf-8"
        ctype = self.headers.get("content-type", "")
        for part in ctype.split(";")[1:]:
            key, _, value = part.strip().partition("=")
            if key.lower() == "charset" and value:
                charset = value.strip().strip('"')
                break
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


Resolver = Callable[[str, int], list[tuple[int, str]]]


def _default_resolver(host: str, port: int) -> list[tuple[int, str]]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    seen: set[str] = set()
    addresses: list[tuple[int, str]] = []
    for family, _, _, _, sockaddr in infos:
        ip = sockaddr[0]
        if ip not in seen:
            seen.add(ip)
            addresses.append((family, ip))
    return addresses


def _is_public_ip(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def validate_url(
    url: str,
    *,
    allowed_ports: tuple[int, ...] = (80, 443),
    resolver: Resolver = _default_resolver,
) -> Target:
    """Validate a URL and return a pinned target, or raise FetchError."""
    raw = (url or "").strip()
    if not raw:
        raise FetchError("invalid_url", "URL is empty")
    if any(ch in raw for ch in ("\n", "\r", "\t", " ")):
        raise FetchError("invalid_url", "URL contains whitespace or control characters")
    try:
        parts = urlsplit(raw)
    except ValueError as exc:
        raise FetchError("invalid_url", f"cannot parse URL: {exc}") from exc

    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise FetchError("blocked_scheme", f"only http/https are allowed, got {scheme or '(none)'}")
    if parts.username or parts.password:
        raise FetchError("blocked_credentials", "URLs with embedded credentials are not allowed")

    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise FetchError("invalid_url", "URL has no host")
    if host in BLOCKED_HOSTNAMES or host.endswith(".local"):
        raise FetchError("blocked_host", f"host is not allowed: {host}")
    if "%" in host:
        raise FetchError("blocked_host", "IPv6 zone identifiers are not allowed")

    default_port = 443 if scheme == "https" else 80
    try:
        port = parts.port or default_port
    except ValueError as exc:
        raise FetchError("invalid_url", f"invalid port: {exc}") from exc
    if port not in allowed_ports:
        raise FetchError(
            "blocked_port",
            f"port {port} is not allowed; allowed ports: {', '.join(map(str, allowed_ports))}",
        )

    # A literal IP bypasses DNS, so validate it directly. Otherwise resolve and
    # require every answer to be public: a split-horizon or rebinding answer
    # must never let the request reach a private network.
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _is_public_ip(host):
            raise FetchError("blocked_ip", f"IP address is not publicly routable: {host}")
        addresses: list[tuple[int, str]] = [(socket.AF_INET6 if literal.version == 6 else socket.AF_INET, host)]
    else:
        try:
            addresses = resolver(host, port)
        except socket.gaierror as exc:
            raise FetchError("dns_error", f"cannot resolve {host}: {exc}") from exc
        if not addresses:
            raise FetchError("dns_error", f"cannot resolve {host}")
        blocked = [ip for _, ip in addresses if not _is_public_ip(ip)]
        if blocked:
            raise FetchError(
                "blocked_ip",
                f"{host} resolves to a non-public address ({blocked[0]}); refusing to connect",
            )

    ip = addresses[0][1]
    try:
        host_header = host.encode("idna").decode("ascii")
    except UnicodeError:
        host_header = host
    if ":" in host_header and not host_header.startswith("["):
        host_header = f"[{host_header}]"
    if port != default_port:
        host_header = f"{host_header}:{port}"
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"

    return Target(
        url=raw,
        scheme=scheme,
        host=host,
        port=port,
        ip=ip,
        host_header=host_header,
        path=path,
    )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection that dials a pre-validated IP but keeps hostname SNI."""

    def __init__(self, host: str, ip: str, port: int, *, timeout: float, context: ssl.SSLContext):
        super().__init__(host, port, timeout=timeout, context=context)
        self._pinned_ip = ip

    def connect(self) -> None:  # noqa: D401 - stdlib override
        sock = socket.create_connection(
            (self._pinned_ip, self.port), self.timeout, self.source_address
        )
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _request_once(
    target: Target,
    *,
    timeout: float,
    max_bytes: int,
    user_agent: str,
    accept: str = "*/*",
) -> FetchResult:
    headers = {
        "Host": target.host_header,
        "User-Agent": user_agent,
        "Accept": accept,
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if target.scheme == "https":
        context = ssl.create_default_context()
        conn: http.client.HTTPConnection = _PinnedHTTPSConnection(
            target.host, target.ip, target.port, timeout=timeout, context=context
        )
    else:
        conn = http.client.HTTPConnection(target.ip, target.port, timeout=timeout)

    try:
        conn.request("GET", target.path, headers=headers)
        response = conn.getresponse()
        status = response.status
        response_headers = {k.lower(): v for k, v in response.getheaders()}
        if status in REDIRECT_STATUSES:
            # Read and discard a small body so the socket can close cleanly.
            response.read(8192)
            return FetchResult(
                url=target.url,
                status=status,
                headers=response_headers,
                body=b"",
                content_type=response_headers.get("content-type", ""),
            )
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = response.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise FetchError(
                    "too_large",
                    f"response exceeds {max_bytes} bytes",
                    url=target.url,
                    status=status,
                )
            chunks.append(chunk)
        return FetchResult(
            url=target.url,
            status=status,
            headers=response_headers,
            body=b"".join(chunks),
            content_type=response_headers.get("content-type", ""),
        )
    except FetchError:
        raise
    except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
        raise FetchError("network", f"{type(exc).__name__}: {exc}", url=target.url) from exc
    finally:
        conn.close()


def safe_get(
    url: str,
    *,
    settings: Settings | None = None,
    timeout: float | None = None,
    max_bytes: int | None = None,
    user_agent: str | None = None,
    accept: str = "*/*",
    resolver: Resolver = _default_resolver,
) -> FetchResult:
    """Fetch a URL with SSRF protection and redirect re-validation."""
    cfg = settings or get_settings()
    target = validate_url(url, allowed_ports=cfg.fetch_allowed_ports, resolver=resolver)
    redirects: list[str] = []
    for _hop in range(cfg.fetch_max_redirects + 1):
        result = _request_once(
            target,
            timeout=timeout or cfg.fetch_timeout,
            max_bytes=max_bytes or cfg.fetch_max_bytes,
            user_agent=user_agent or cfg.fetch_user_agent,
            accept=accept,
        )
        if result.status not in REDIRECT_STATUSES:
            result.redirects = redirects
            return result
        location = result.headers.get("location", "").strip()
        if not location:
            raise FetchError("bad_redirect", "redirect response without Location", url=target.url)
        next_url = urljoin(target.url, location)
        redirects.append(next_url)
        target = validate_url(next_url, allowed_ports=cfg.fetch_allowed_ports, resolver=resolver)
    raise FetchError("too_many_redirects", "too many redirects", url=url)
