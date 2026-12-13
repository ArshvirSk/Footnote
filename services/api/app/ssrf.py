"""Outbound SSRF validation and bounded safe HTTP client for server-side fetches."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from services.api.app.config import settings

DEFAULT_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
DEFAULT_MAX_REDIRECTS = 5
DEFAULT_TIMEOUT_SECONDS = 10.0

_BLOCKED_HOSTNAMES = frozenset({
    "metadata.google.internal",
    "metadata.goog",
    "metadata",
    "instance-data",
})


class SSRFBlockedError(ValueError):
    """Raised when an outbound URL violates SSRF safety policies."""


class RobotsDisallowedError(SSRFBlockedError):
    """Raised when robots.txt forbids fetching the target URL."""


def effective_allow_loopback(override: bool | None = None) -> bool:
    """Loopback is strictly blocked in production; configurable in dev/test only."""
    if (settings.environment or "").strip().lower() == "production":
        return False
    if override is not None:
        return override
    return bool(settings.ssrf_allow_loopback_non_prod)


def is_blocked_ip(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_loopback: bool = False,
) -> bool:
    """Return True if an IPv4/IPv6 address belongs to a private, metadata, link-local, or restricted range."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped

    # Check loopback before is_private (Python >=3.11 sets is_private=True on 127.0.0.0/8).
    if ip_obj.is_loopback:
        return not allow_loopback

    if (
        ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        return True

    # Explicit IPv4 CGNAT (100.64.0.0/10) check for strict safety
    return isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in ipaddress.ip_network("100.64.0.0/10")


async def validate_outbound_url(
    url: str,
    *,
    allow_loopback: bool | None = None,
    skip_dns: bool = False,
) -> str:
    """Validate URL scheme, credentials, hostname, and resolved IP addresses against SSRF."""
    raw = (url or "").strip()
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise SSRFBlockedError(f"Blocked URL scheme: {scheme or 'missing'}")

    if parsed.username or parsed.password:
        raise SSRFBlockedError("Blocked URL containing embedded credentials")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFBlockedError("Blocked URL with missing hostname")

    allow_lb = effective_allow_loopback(allow_loopback)
    if hostname in _BLOCKED_HOSTNAMES:
        raise SSRFBlockedError(f"Blocked metadata hostname: {hostname}")

    if hostname == "localhost" and not allow_lb:
        raise SSRFBlockedError("Blocked loopback hostname: localhost")

    # Reject raw IP literals first
    try:
        ip_lit = ipaddress.ip_address(hostname)
    except ValueError:
        ip_lit = None

    if ip_lit is not None:
        if is_blocked_ip(ip_lit, allow_loopback=allow_lb):
            raise SSRFBlockedError(f"Blocked IP address target: {hostname}")
        return raw

    if skip_dns:
        return raw

    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        infos = await asyncio.to_thread(
            socket.getaddrinfo,
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise SSRFBlockedError(f"DNS resolution failed for {hostname}: {exc}") from exc

    if not infos:
        raise SSRFBlockedError(f"DNS returned no addresses for {hostname}")

    for info in infos:
        sockaddr = info[4]
        addr_str = str(sockaddr[0]).split("%", 1)[0]
        try:
            resolved_ip = ipaddress.ip_address(addr_str)
        except ValueError as exc:
            raise SSRFBlockedError(f"Unparseable resolved address for {hostname}") from exc
        if is_blocked_ip(resolved_ip, allow_loopback=allow_lb):
            raise SSRFBlockedError(f"Blocked resolved IP {addr_str} for host {hostname}")

    return raw


async def _send_bounded(
    client: httpx.AsyncClient,
    *,
    method: str,
    url: str,
    headers: dict[str, str] | None,
    auth: Any | None,
    json_body: Any | None,
    max_bytes: int,
) -> httpx.Response:
    req_kwargs: dict[str, Any] = {}
    if headers:
        req_kwargs["headers"] = headers
    if auth is not None:
        req_kwargs["auth"] = auth
    if json_body is not None:
        req_kwargs["json"] = json_body

    async with client.stream(method, url, **req_kwargs) as resp:
        cl = resp.headers.get("content-length")
        if cl:
            try:
                if int(cl) > max_bytes:
                    raise SSRFBlockedError(f"Response exceeds max byte limit ({max_bytes})")
            except ValueError:
                pass
        chunks: list[bytes] = []
        total = 0
        async for chunk in resp.aiter_bytes():
            total += len(chunk)
            if total > max_bytes:
                raise SSRFBlockedError(f"Response body exceeded max byte limit ({max_bytes})")
            chunks.append(chunk)
        content = b"".join(chunks)
        return httpx.Response(
            status_code=resp.status_code,
            headers=resp.headers,
            content=content,
            request=resp.request,
        )


async def check_robots_allowed(
    url: str,
    *,
    client: httpx.AsyncClient,
    user_agent: str = "FootnoteBot/1.0",
    allow_loopback: bool | None = None,
    skip_dns: bool = False,
) -> bool:
    """Check origin /robots.txt via safe_fetch before crawling target URL."""
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        r_resp = await safe_fetch(
            robots_url,
            client=client,
            headers={"User-Agent": user_agent},
            max_bytes=256 * 1024,
            max_redirects=2,
            respect_robots=False,
            allow_loopback=allow_loopback,
            skip_dns=skip_dns,
        )
    except SSRFBlockedError:
        raise
    except Exception:
        return True

    if r_resp.status_code == 200:
        rp = RobotFileParser()
        rp.parse(r_resp.text.splitlines())
        return bool(rp.can_fetch(user_agent, url))
    return True


async def safe_fetch(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    auth: Any | None = None,
    json_body: Any | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    respect_robots: bool = False,
    user_agent: str = "FootnoteBot/1.0",
    allow_loopback: bool | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    client: httpx.AsyncClient | None = None,
    skip_dns: bool | None = None,
) -> httpx.Response:
    """Execute a bounded HTTP fetch with pre-request & per-redirect SSRF validation."""
    use_skip_dns = bool(skip_dns) if skip_dns is not None else isinstance(transport, httpx.MockTransport)
    if client is not None and skip_dns is None and isinstance(getattr(client, "_transport", None), httpx.MockTransport):
        use_skip_dns = True

    current_url = await validate_outbound_url(url, allow_loopback=allow_loopback, skip_dns=use_skip_dns)

    owns_client = client is None
    active_client = client or httpx.AsyncClient(
        timeout=min(float(timeout), 20.0),
        follow_redirects=False,
        transport=transport,
    )
    try:
        if respect_robots:
            allowed = await check_robots_allowed(
                current_url,
                client=active_client,
                user_agent=user_agent,
                allow_loopback=allow_loopback,
                skip_dns=use_skip_dns,
            )
            if not allowed:
                raise RobotsDisallowedError(f"Blocked by robots.txt for {user_agent}")

        for _ in range(max_redirects + 1):
            resp = await _send_bounded(
                active_client,
                method=method,
                url=current_url,
                headers=headers,
                auth=auth,
                json_body=json_body,
                max_bytes=max_bytes,
            )
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = (resp.headers.get("location") or "").strip()
                if not loc:
                    return resp
                next_url = urljoin(current_url, loc)
                current_url = await validate_outbound_url(
                    next_url,
                    allow_loopback=allow_loopback,
                    skip_dns=use_skip_dns,
                )
                if resp.status_code in (301, 302, 303) and method.upper() not in ("GET", "HEAD"):
                    method = "GET"
                    json_body = None
                continue
            return resp

        raise SSRFBlockedError(f"Exceeded max redirects ({max_redirects})")
    finally:
        if owns_client:
            await active_client.aclose()
