"""The address of an offer may be typed by anyone: the server never reads its own network for them."""

from __future__ import annotations

import http.server
import socket
import threading

import pytest
import requests

from services import safe_fetch
from services.safe_fetch import fetch_page, is_public_address


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "10.0.0.5", "172.18.0.2", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0",
        "::1", "fe80::1%eth0", "fd00::1", "::ffff:127.0.0.1", "64:ff9b::a00:5", "2002:7f00:1::",
    ],
)
def test_private_addresses(address):
    assert not is_public_address(address)


@pytest.mark.parametrize("address", ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"])
def test_public_addresses(address):
    assert is_public_address(address)


@pytest.fixture()
def site():
    """A small server on this machine; ``seen`` lists what it was asked."""
    seen: list[str] = []

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == "/away":
                self.send_response(302)
                self.send_header("Location", f"http://localhost:{server.server_port}/secret")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"x" * (3_000_000 if self.path == "/big" else 5))

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, seen
    server.shutdown()
    server.server_close()


def test_this_machine_is_never_asked(site):
    port, seen = site
    for host in ("127.0.0.1", "localhost", "[::ffff:127.0.0.1]"):
        with pytest.raises(requests.RequestException):
            fetch_page(f"http://{host}:{port}/secret", timeout=2)
    assert seen == []


def test_a_redirection_is_checked_too(site, monkeypatch):
    port, seen = site
    # The first look-up passes for a public site, the next ones do not.
    answers = iter([True])
    monkeypatch.setattr(safe_fetch, "is_public_address", lambda _address: next(answers, False))
    with pytest.raises(requests.RequestException):
        fetch_page(f"http://127.0.0.1:{port}/away", timeout=2)
    assert seen == ["/away"]


def test_a_page_too_long_is_cut(site, monkeypatch):
    port, _ = site
    monkeypatch.setattr(safe_fetch, "is_public_address", lambda _address: True)
    assert fetch_page(f"http://127.0.0.1:{port}/", timeout=2).text == "xxxxx"
    assert len(fetch_page(f"http://127.0.0.1:{port}/big", timeout=2).content) == safe_fetch.MAX_BYTES


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/a", "https://"])
def test_only_web_pages(url):
    with pytest.raises((requests.RequestException, socket.error)):
        fetch_page(url, timeout=2)
