"""One web service for the interface and the API (free hosting such as Render).

On a VPS, Caddy does this routing (deploy/Caddyfile). Here a small ASGI wrapper
does the same so a single container answers on a single port:

- ``/dashboard*`` and ``/api/admin/*`` go to the API unchanged;
- ``/emplois/...``, ``/sitemap.xml``, ``/robots.txt`` and ``/.well-known/security.txt`` too: search engines read them;
- ``/api/...`` goes to the API without the ``/api`` prefix;
- everything else is the React build, with ``index.html`` for unknown paths.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.responses import FileResponse, RedirectResponse, Response

ASSETS_CACHE = "public, max-age=31536000, immutable"
# The same as (protection) in deploy/Caddyfile.
PROTECTION = {
    "Strict-Transport-Security": "max-age=31536000",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}
# Only our own scripts run, even if someone manages to write one in a page. Also in the Caddyfile.
PAGE_POLICY = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "media-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "frame-src https://www.youtube-nocookie.com https://player.vimeo.com https://www.dailymotion.com",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)


def _goes_to_api_unchanged(path: str) -> bool:
    return path in ("/dashboard", "/api/admin", "/sitemap.xml", "/robots.txt", "/.well-known/security.txt") or path.startswith(
        ("/dashboard/", "/api/admin/", "/emplois/")
    )


class SingleHostApp:
    def __init__(self, api: Any, static_dir: Path) -> None:
        self.api = api
        self.static_dir = Path(static_dir).resolve()

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.api(scope, receive, send)  # lifespan: API startup and shutdown
            return

        async def send_protected(message: dict) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(PROTECTION)
                headers.setdefault("Content-Security-Policy", PAGE_POLICY)  # the dashboard has its own
            await send(message)

        await self._answer(scope, receive, send_protected)

    async def _answer(self, scope: dict, receive: Any, send: Any) -> None:
        path = scope.get("path") or "/"
        if _goes_to_api_unchanged(path):
            await self.api(scope, receive, send)
            return
        if path == "/api" or path.startswith("/api/"):
            inner = path[len("/api"):] or "/"
            child = dict(scope)
            child["path"] = inner
            child["raw_path"] = inner.encode("utf-8")
            await self.api(child, receive, send)
            return
        response = self._static_response(path, scope.get("method", "GET"))
        await response(scope, receive, send)

    def _static_response(self, path: str, method: str) -> Response:
        if method not in ("GET", "HEAD"):
            return Response(status_code=405)
        # Old links from the transition period (/app/...) keep working.
        if path == "/app" or path.startswith("/app/"):
            return RedirectResponse(path[len("/app"):] or "/", status_code=301)
        candidate = (self.static_dir / path.lstrip("/")).resolve()
        if candidate.is_file() and candidate.is_relative_to(self.static_dir):
            headers = {"Cache-Control": ASSETS_CACHE} if path.startswith("/assets/") else {"Cache-Control": "no-cache"}
            media_type = mimetypes.guess_type(candidate.name)[0]
            return FileResponse(candidate, headers=headers, media_type=media_type)
        index = self.static_dir / "index.html"
        if not index.is_file():
            return Response("Interface introuvable : lancez « npm run build » dans frontend/.", status_code=404)
        return FileResponse(index, headers={"Cache-Control": "no-cache"}, media_type="text/html")
