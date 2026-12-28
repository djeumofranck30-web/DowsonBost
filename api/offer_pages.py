"""Pages for visitors and search engines: one per offer online, the sitemap and robots.txt.

Served at the root of the site, not under ``/api`` (deploy/Caddyfile, api/single_host.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse, PlainTextResponse

from config import get_app_base_url, get_secret
from services import offer_pages

router = APIRouter(include_in_schema=False)
_READ = ["GET", "HEAD"]


@router.api_route(offer_pages.PATH_PREFIX + "/{slug}", methods=_READ)
def read_offer_page(slug: str) -> HTMLResponse:
    offer = offer_pages.find_offer(slug)
    page = offer_pages.offer_page(offer) if offer else offer_pages.missing_page()
    return HTMLResponse(page, status_code=200 if offer else 404, headers={"Cache-Control": "no-cache"})


@router.api_route("/sitemap.xml", methods=_READ)
def read_sitemap() -> Response:
    return Response(offer_pages.sitemap(), media_type="application/xml")


@router.api_route("/.well-known/security.txt", methods=_READ)
def read_security_contact() -> PlainTextResponse:
    """Where to write about a security problem (RFC 9116). Nothing without an address."""
    contact = get_secret("PRIVACY_CONTACT_EMAIL")
    if not contact:
        return PlainTextResponse("", status_code=404)
    base = get_app_base_url()
    # The standard asks for a date within a year.
    expires = (datetime.now(timezone.utc) + timedelta(days=180)).strftime("%Y-%m-%dT00:00:00Z")
    lines = [
        f"Contact: mailto:{contact}", f"Expires: {expires}", "Preferred-Languages: fr, en",
        f"Canonical: {base}/.well-known/security.txt", f"Policy: {base}/regles#securite",
    ]
    return PlainTextResponse("\n".join(lines) + "\n")


@router.api_route("/robots.txt", methods=_READ)
def read_robots() -> PlainTextResponse:
    return PlainTextResponse(offer_pages.robots())
