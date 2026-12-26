"""Pages for visitors and search engines: one per offer online, the sitemap and robots.txt.

Served at the root of the site, not under ``/api`` (deploy/Caddyfile, api/single_host.py).
"""

from __future__ import annotations

from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse, PlainTextResponse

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


@router.api_route("/robots.txt", methods=_READ)
def read_robots() -> PlainTextResponse:
    return PlainTextResponse(offer_pages.robots())
