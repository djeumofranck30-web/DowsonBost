"""Public page of each company offer, readable by search engines and by Google Jobs.

The interface draws the page. Search engines and the previews of social networks
often read only the first answer of the server: the title, the text of the offer and
its ``JobPosting`` data are therefore written in it.
https://developers.google.com/search/docs/appearance/structured-data/job-posting
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

import requests

from config import get_app_base_url
from observability import get_logger
from services.company_offers import open_offers
from world_geo import COUNTRY_NAME_TO_CODE, FRENCH_COUNTRY_SPELLINGS

logger = get_logger(__name__)

PATH_PREFIX = "/emplois"
# Most addresses accepted in one sitemap.
SITEMAP_LIMIT = 50_000

_WORK_MODES = {"onsite": "Présentiel", "hybrid": "Hybride", "remote": "Télétravail"}
_DIPLOMAS = {"cap": "CAP / BEP", "bac": "Bac", "bac2": "Bac +2", "bac3": "Bac +3", "bac5": "Bac +5", "bac8": "Doctorat"}
# Values of Google. A CDI says nothing of the hours, so its type is left out.
_EMPLOYMENT_TYPES = {
    "CDD": "TEMPORARY", "Intérim": "TEMPORARY", "Freelance": "CONTRACTOR", "Stage": "INTERN", "Alternance": "OTHER",
}
_CREDENTIALS = {
    "cap": "professional certificate", "bac": "high school", "bac2": "associate degree", "bac3": "bachelor degree",
    "bac5": "postgraduate degree", "bac8": "postgraduate degree",
}

_BARE_SHELL = (
    '<!doctype html><html lang="fr"><head><meta charset="UTF-8" />'
    '<meta name="viewport" content="width=device-width, initial-scale=1.0" />'
    '<title>DowsonBost</title></head><body><div id="root"></div></body></html>'
)
_SHELL_SECONDS = 60
_shell_lock = threading.Lock()
_shell: tuple[float, str] = (0.0, "")


def offer_path(offer: dict[str, Any]) -> str:
    """Same address as ``offerPath`` of the interface. Only the number counts."""
    plain = unicodedata.normalize("NFKD", offer["title"])
    plain = re.sub(r"[\u0300-\u036f]", "", plain).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    return f"{PATH_PREFIX}/{offer['id']}{f'-{slug}' if slug else ''}"


def find_offer(slug: str) -> dict[str, Any] | None:
    """Offer of an address such as ``12-developpeur-python``, while it is online."""
    number = re.match(r"(\d{1,9})(?:-|$)", slug)
    offers = open_offers(int(number[1])) if number else []
    return offers[0] if offers else None


_MONEY = {"EUR": "€", "XAF": "F CFA", "XOF": "F CFA"}


def _pay(offer: dict[str, Any]) -> tuple[int, int, str, str]:
    """As the company wrote it: lowest, highest, currency, period."""
    if offer["pay_min"] or offer["pay_max"]:
        return offer["pay_min"], offer["pay_max"], offer["pay_currency"], offer["pay_period"]
    return offer["salary_min"], offer["salary_max"], "EUR", "year"


def _facts(offer: dict[str, Any]) -> list[tuple[str, str]]:
    """What the page lists under the description."""
    low, high, currency, period = _pay(offer)
    amounts = [f"{value:,}".replace(",", " ") for value in dict.fromkeys((low, high)) if value]
    level = "langue maternelle" if offer["language_level"] == "native" else offer["language_level"]
    languages = ", ".join(offer["languages"])
    years = offer["min_experience_years"]
    facts = (
        ("Contrat", offer["contract_type"]),
        ("Postes à pourvoir", str(offer["openings"]) if offer["openings"] > 1 else ""),
        ("Mode de travail", _WORK_MODES.get(offer["work_mode"], "")),
        ("Salaire", f"{' – '.join(amounts)} {_MONEY.get(currency, currency)} brut par {'mois' if period == 'month' else 'an'}" if amounts else ""),
        ("Candidats à l'étranger", "Bienvenus" if offer["open_abroad"] else ""),
        ("Compétences obligatoires", ", ".join(offer["required_skills"])),
        ("Atouts", ", ".join(offer["preferred_skills"])),
        ("Expérience", f"{years} an(s) minimum" if years else ""),
        ("Diplôme", _DIPLOMAS.get(offer["min_diploma"], "")),
        ("Langues", f"{languages} ({level})" if languages and level else languages),
        ("Certifications et permis", ", ".join(offer["certifications"])),
    )
    return [(label, value) for label, value in facts if value]


def _description_html(offer: dict[str, Any]) -> str:
    text = offer["description"].replace("\r\n", "\n")
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    lines = "".join(f"<p>{escape(part).replace(chr(10), '<br>')}</p>" for part in paragraphs)
    facts = "".join(f"<li>{escape(label)} : {escape(value)}</li>" for label, value in _facts(offer))
    return f"{lines}<ul>{facts}</ul>"


def job_posting(offer: dict[str, Any]) -> dict[str, Any]:
    """``JobPosting`` data: only what the company wrote and what the page shows."""
    company, base = offer["company"], get_app_base_url()
    code = COUNTRY_NAME_TO_CODE.get(offer["country"], offer["country"])
    organization = {"@type": "Organization", "name": company["name"]}
    if company["website"]:
        organization["sameAs"] = company["website"]
    if company["logo"]:
        organization["logo"] = f"{base}/api/company-images/{company['logo']}"
    data: dict[str, Any] = {
        "@context": "https://schema.org/",
        "@type": "JobPosting",
        "title": offer["title"],
        "description": _description_html(offer),
        "identifier": {"@type": "PropertyValue", "name": company["name"], "value": str(offer["id"])},
        "datePosted": offer["published_at"],
        "hiringOrganization": organization,
        "url": f"{base}{offer_path(offer)}",
    }
    if offer["openings"] > 1:
        data["totalJobOpenings"] = offer["openings"]
    if offer["closes_on"]:
        data["validThrough"] = f"{offer['closes_on']}T23:59:59+00:00"
    if offer["work_mode"] == "remote":
        data["jobLocationType"] = "TELECOMMUTE"
        data["applicantLocationRequirements"] = {"@type": "Country", "name": code}
    else:
        address = {"addressLocality": offer["city"], "addressRegion": offer["region"], "addressCountry": code}
        data["jobLocation"] = {
            "@type": "Place",
            "address": {"@type": "PostalAddress", **{key: value for key, value in address.items() if value}},
        }
    if offer["contract_type"] in _EMPLOYMENT_TYPES:
        data["employmentType"] = _EMPLOYMENT_TYPES[offer["contract_type"]]
    low, high, currency, period = _pay(offer)
    if low or high:
        amount = {"minValue": low, "maxValue": high} if low and high and low != high else {"value": low or high}
        data["baseSalary"] = {
            "@type": "MonetaryAmount",
            "currency": currency,
            "value": {"@type": "QuantitativeValue", **amount, "unitText": period.upper()},
        }
    if offer["required_skills"]:
        data["skills"] = ", ".join(offer["required_skills"])
    if offer["min_experience_years"]:
        data["experienceRequirements"] = {
            "@type": "OccupationalExperienceRequirements",
            "monthsOfExperience": offer["min_experience_years"] * 12,
        }
    if offer["min_diploma"] in _CREDENTIALS:
        data["educationRequirements"] = {
            "@type": "EducationalOccupationalCredential",
            "credentialCategory": _CREDENTIALS[offer["min_diploma"]],
        }
    return data


def _interface_shell() -> str:
    """``index.html`` of the interface: on this disk (single service) or in its own container.

    Kept for a minute only: its scripts change name at each update.
    """
    global _shell
    dist = Path(os.getenv("FRONTEND_DIST_DIR") or Path(__file__).resolve().parents[1] / "frontend" / "dist")
    if (dist / "index.html").is_file():
        return (dist / "index.html").read_text(encoding="utf-8")
    url = os.getenv("FRONTEND_INDEX_URL", "").strip()
    if not url:
        return _BARE_SHELL
    with _shell_lock:
        read_at, page = _shell
        if not page or time.monotonic() - read_at > _SHELL_SECONDS:
            try:
                answer = requests.get(url, timeout=3)
                answer.raise_for_status()
                answer.encoding = "utf-8"
                page = answer.text
                _shell = (time.monotonic(), page)
            except requests.RequestException:
                logger.warning("The interface could not be read at %s", url)
        return page or _BARE_SHELL


def _fill(title: str, head: str, body: str) -> str:
    page = re.sub(r"<title>.*?</title>|<meta name=\"description\"[^>]*>", "", _interface_shell(), flags=re.DOTALL)
    page = page.replace("</head>", f"<title>{escape(title)}</title>{head}</head>", 1)
    return page.replace('<div id="root"></div>', f'<div id="root">{body}</div>', 1)


def missing_page() -> str:
    """The interface says that the offer is gone; search engines forget the address."""
    return _fill("Offre introuvable · DowsonBost", '<meta name="robots" content="noindex" />', "")


def offer_page(offer: dict[str, Any]) -> str:
    company, base = offer["company"], get_app_base_url()
    url = f"{base}{offer_path(offer)}"
    country = FRENCH_COUNTRY_SPELLINGS.get(offer["country"], offer["country"])
    place = offer["city"] or offer["region"] or country
    title = f"{offer['title']} · {company['name']} · {place}"
    summary = " ".join(offer["description"].split())
    if len(summary) > 160:
        summary = summary[:159].rsplit(" ", 1)[0] + "…"
    image = offer["image"] or company["logo"]
    metas = [
        ("name", "description", summary),
        ("property", "og:type", "website"),
        ("property", "og:site_name", "DowsonBost"),
        ("property", "og:title", title),
        ("property", "og:description", summary),
        ("property", "og:url", url),
        *([("property", "og:image", f"{base}/api/company-images/{image}")] if image else []),
        ("name", "twitter:card", "summary_large_image" if offer["image"] else "summary"),
    ]
    # "<" would let the text of an offer close the script.
    data = json.dumps(job_posting(offer), ensure_ascii=False).replace("<", "\\u003c")
    head = (
        f'<link rel="canonical" href="{escape(url)}" />'
        + "".join(f'<meta {kind}="{name}" content="{escape(value)}" />' for kind, name, value in metas)
        + f'<script type="application/ld+json">{data}</script>'
    )
    published = date.fromisoformat(offer["published_at"][:10]).strftime("%d/%m/%Y")
    closing = f" · à pourvoir avant le {date.fromisoformat(offer['closes_on']):%d/%m/%Y}" if offer["closes_on"] else ""
    where = ", ".join(dict.fromkeys(part for part in (offer["city"], offer["region"], country) if part))
    # Replaced by the interface as soon as it starts.
    body = (
        f'<main class="welcome-wrap"><h1>{escape(offer["title"])}</h1>'
        f"<p>{escape(company['name'])} · {escape(where)}</p>{_description_html(offer)}"
        f"<p>Publiée le {published}{closing}</p>"
        '<p><a href="/inscription">Créer un compte pour postuler</a></p></main>'
    )
    return _fill(title, head, body)


def sitemap() -> str:
    """Home page and offers online. An offer that closes leaves the list."""
    base = get_app_base_url()
    offers = "".join(
        f"<url><loc>{escape(base + offer_path(offer))}</loc><lastmod>{escape(offer['updated_at'])}</lastmod></url>"
        for offer in open_offers()[: SITEMAP_LIMIT - 1]
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{escape(base)}/</loc></url>{offers}</urlset>'
    )


def robots() -> str:
    # /api stays open: Google draws the pages, and they read their data there.
    return f"User-agent: *\nAllow: /\n\nSitemap: {get_app_base_url()}/sitemap.xml\n"
