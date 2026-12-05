"""Where FORGE may send a provider request (server-side request forgery guard).

A base URL is chosen by a workspace owner, but the request is made by the server, so a URL like
``http://169.254.169.254/`` (cloud metadata) or ``http://10.0.0.5/admin`` must not become a way
into the server's network. Rules:
- http or https only, no user:password@ in the URL;
- link-local addresses (cloud metadata) are always refused;
- private, loopback and other non-global addresses (including 100.64.0.0/10) are refused
  unless the host allows them (self-hosted FORGE next to Ollama on the same machine or LAN:
  ``ALLOW_PRIVATE_PROVIDER_URLS``);
- plain http is allowed only to private or loopback addresses (a local Ollama); public
  endpoints must use https, so keys never cross the internet unencrypted.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from forge_core.errors import InvalidError

IpAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
type Resolver = Callable[[str], Awaitable[list[IpAddress]]]


def normalise_base_url(url: str) -> str:
    url = url.strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise InvalidError("The address must start with http:// or https:// and name a host.")
    if parts.username or parts.password:
        raise InvalidError("Don't put a user name or password in the address.")
    if parts.query or parts.fragment:
        raise InvalidError("The address can't contain ? or #.")
    return url


def _is_private(ip: IpAddress) -> bool:
    """Anything not globally routable counts as private: RFC 1918, loopback, unique-local IPv6,
    and also shared address space (100.64.0.0/10, used by carrier NAT, Tailscale and some cloud
    metadata services such as 100.100.100.200), which ``is_private`` alone misses."""
    return not ip.is_global or ip.is_private or ip.is_loopback


async def resolve(host: str) -> list[IpAddress]:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        raise InvalidError(f"The host {host!r} couldn't be found.") from None
    return [ipaddress.ip_address(info[4][0]) for info in infos]


async def check_destination(url: str, *, allow_private: bool, resolver: Resolver = resolve) -> str:
    """Validate and return the normalised URL, or raise ``InvalidError`` saying why not."""
    url = normalise_base_url(url)
    parts = urlsplit(url)
    host = parts.hostname or ""
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        addresses = await resolver(host)
    for ip in addresses:
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise InvalidError("That address is not allowed.")
        if _is_private(ip) and not allow_private:
            raise InvalidError(
                "Private and local network addresses are turned off on this server. "
                "An administrator can allow them with ALLOW_PRIVATE_PROVIDER_URLS."
            )
    if parts.scheme == "http" and not all(_is_private(ip) for ip in addresses):
        raise InvalidError("Use https:// for providers on the internet.")
    return url
