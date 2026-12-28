"""Reads a web page whose address comes from an offer, so possibly typed by anyone.

The server must not read its own network for a visitor: the address really connected to is
checked at each connection, before anything is sent. A name that points to a private address,
a redirection to one, or a name that changes between two look-ups are all refused.
"""

from __future__ import annotations

import ipaddress
import socket
import time
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import NewConnectionError

PAGE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; DowsonBost/1.0)",
    "Accept": "text/html,application/xhtml+xml",
}
MAX_BYTES = 2_000_000


def is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        # An IPv4 address may hide in an IPv6 one.
        inside = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if ip in ipaddress.ip_network("64:ff9b::/96"):
            inside = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        ip = inside or ip
    return ip.is_global and not ip.is_multicast


class _PublicOnly:
    def _new_conn(self) -> socket.socket:
        sock = super()._new_conn()  # type: ignore[misc]
        if not is_public_address(sock.getpeername()[0]):
            sock.close()
            raise NewConnectionError(self, "Address of a private network")  # type: ignore[arg-type]
        return sock


class _PublicHTTPConnection(_PublicOnly, HTTPConnection):
    pass


class _PublicHTTPSConnection(_PublicOnly, HTTPSConnection):
    pass


class _PublicHTTPPool(HTTPConnectionPool):
    ConnectionCls = _PublicHTTPConnection


class _PublicHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPSConnection


class _PublicAdapter(HTTPAdapter):
    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _PublicHTTPPool, "https": _PublicHTTPSPool}


def fetch_page(url: str, *, timeout: float) -> requests.Response:
    """The page, cut at ``MAX_BYTES``. Raises ``requests.RequestException`` like ``requests.get``."""
    until = time.monotonic() + 2 * timeout
    with requests.Session() as session:
        # A proxy of the environment would connect in our place, without the check.
        session.trust_env = False
        session.max_redirects = 5
        for scheme in ("http://", "https://"):
            session.mount(scheme, _PublicAdapter())
        with session.get(url, timeout=timeout, headers=PAGE_HEADERS, stream=True) as response:
            body = bytearray()
            for chunk in response.iter_content(65_536):
                body += chunk
                if len(body) >= MAX_BYTES or time.monotonic() > until:
                    break
            response._content = bytes(body[:MAX_BYTES])
            response._content_consumed = True
            return response
