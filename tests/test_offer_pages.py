"""Public page of an offer, as search engines and Google Jobs read it."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

from services import offer_pages
from tests.test_company_api import OFFER, admin, client, company  # noqa: F401

BASE = "https://dowsonbost.example"
SHELL = (
    '<!doctype html><html lang="fr"><head><title>DowsonBost</title><meta name="description" content="Accueil" />'
    '<script type="module" src="/assets/app.js"></script></head><body><div id="root"></div></body></html>'
)


@pytest.fixture(autouse=True)
def site(tmp_path, monkeypatch):
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text(SHELL, encoding="utf-8")
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(tmp_path / "dist"))
    monkeypatch.setenv("APP_BASE_URL", BASE)


@pytest.fixture()
def approved(admin, company):  # noqa: F811
    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})
    return company


def posting(page: str) -> dict:
    return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.DOTALL)[1])


def test_page_holds_the_text_and_the_google_data(client, approved):  # noqa: F811
    closes_on = (date.today() + timedelta(days=30)).isoformat()
    offer = approved("POST", "/company/offers", {
        **OFFER, "contract_type": "CDD", "closes_on": closes_on, "salary_min": 40000, "salary_max": 50000,
        "min_experience_years": 2, "min_diploma": "bac3",
    })
    path = f"/emplois/{offer['id']}-developpeur-python"
    answer = client.get(path)
    assert answer.status_code == 200 and client.head(path).status_code == 200
    page = answer.text
    assert page.count("<title>") == 1 and "<title>Développeur Python · Acme · Paris</title>" in page
    assert page.count('name="description"') == 1 and "/assets/app.js" in page
    assert f'<link rel="canonical" href="{BASE}{path}" />' in page
    assert "<h1>Développeur Python</h1>" in page and OFFER["description"] in page
    assert "40 000 – 50 000 € brut par an" in page

    data = posting(page)
    assert (data["@type"], data["title"], data["employmentType"]) == ("JobPosting", "Développeur Python", "TEMPORARY")
    assert data["datePosted"] == offer["published_at"] and data["validThrough"].startswith(closes_on)
    assert data["hiringOrganization"] == {"@type": "Organization", "name": "Acme", "sameAs": "https://acme.fr"}
    assert data["jobLocation"]["address"] == {
        "@type": "PostalAddress", "addressLocality": "Paris", "addressRegion": "Île-de-France", "addressCountry": "FR",
    }
    assert data["baseSalary"]["value"] == {
        "@type": "QuantitativeValue", "minValue": 40000, "maxValue": 50000, "unitText": "YEAR",
    }
    assert data["experienceRequirements"]["monthsOfExperience"] == 24
    # Neither the contact, the address nor the filters that sort the candidates.
    shown = client.get(f"/public-offers/{offer['id']}")
    for text in (page, shown.text):
        assert not any(secret in text for secret in ("rh@acme.fr", "Rita", "rue de la Paix", "min_score", "strict_filters"))
    assert shown.json()["company"]["name"] == "Acme"


def test_remote_offer_has_a_country_instead_of_a_place(client, approved):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "work_mode": "remote"})
    data = posting(client.get(f"/emplois/{offer['id']}").text)
    assert data["jobLocationType"] == "TELECOMMUTE" and "jobLocation" not in data
    assert data["applicantLocationRequirements"] == {"@type": "Country", "name": "FR"}
    assert not {"baseSalary", "employmentType", "validThrough"} & set(data)


def test_text_of_a_company_cannot_add_code(client, approved):  # noqa: F811
    attack = '</script><script>alert(1)</script>"><img src=x onerror=alert(1)>'
    offer = approved("POST", "/company/offers", {**OFFER, "title": attack, "description": attack * 2, "required_skills": [attack]})
    page = client.get(f"/emplois/{offer['id']}").text
    assert "<script>alert" not in page and "<img" not in page
    assert posting(page)["title"] == attack


def test_only_offers_online_have_a_page(client, admin, company):  # noqa: F811
    offer = company("POST", "/company/offers", OFFER)
    path = f"/emplois/{offer['id']}-developpeur-python"

    def online() -> bool:
        listed = path in client.get("/sitemap.xml").text
        found = client.get(path).status_code
        assert (found, client.get(f"/public-offers/{offer['id']}").status_code) == ((200, 200) if listed else (404, 404))
        return listed

    assert not online()  # the company is not approved yet
    admin("POST", f"/api/admin/companies/{company.user['id']}/status", {"status": "approved"})
    assert online()
    company("PUT", f"/company/offers/{offer['id']}", {**OFFER, "status": "closed"})
    assert not online()
    gone = client.get(path).text
    assert "noindex" in gone and "ld+json" not in gone and "/assets/app.js" in gone
    company("PUT", f"/company/offers/{offer['id']}", OFFER)
    assert online()
    from database import connect

    with connect() as conn:
        conn.execute("UPDATE company_offers SET closes_on = '2020-01-01'")
    assert not online()
    for wrong in ("abc", "0", "99999999999999999999", f"{offer['id']}abc"):
        assert client.get(f"/emplois/{wrong}").status_code == 404


def test_sitemap_and_robots(client, approved):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    tree = ElementTree.fromstring(client.get("/sitemap.xml").text)
    name = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    assert [node.text for node in tree.iter(f"{name}loc")] == [f"{BASE}/", f"{BASE}/emplois/{offer['id']}-developpeur-python"]
    assert f"Sitemap: {BASE}/sitemap.xml" in client.get("/robots.txt").text


def test_interface_is_read_from_its_container(monkeypatch, tmp_path):
    calls = []

    class Answer:
        text = SHELL
        encoding = ""

        def raise_for_status(self):
            pass

    def read(url, timeout):
        calls.append(url)
        if len(calls) > 1:
            raise offer_pages.requests.ConnectionError("down")
        return Answer()

    monkeypatch.setenv("FRONTEND_DIST_DIR", str(tmp_path / "nothing"))
    monkeypatch.setattr(offer_pages, "_shell", (0.0, ""))
    assert "root" in offer_pages.missing_page()  # neither a build nor an address
    monkeypatch.setenv("FRONTEND_INDEX_URL", "http://frontend/")
    monkeypatch.setattr(offer_pages.requests, "get", read)
    assert "/assets/app.js" in offer_pages.missing_page() and "/assets/app.js" in offer_pages.missing_page()
    assert calls == ["http://frontend/"]  # kept for a minute
    monkeypatch.setattr(offer_pages, "_SHELL_SECONDS", -1)
    assert "/assets/app.js" in offer_pages.missing_page()  # the last one read, when the container restarts


def test_single_service_sends_these_addresses_to_the_api(client, approved, tmp_path):  # noqa: F811
    from api.main import app
    from api.single_host import SingleHostApp

    offer = approved("POST", "/company/offers", OFFER)
    site = TestClient(SingleHostApp(app, tmp_path / "dist"))
    assert "ld+json" in site.get(f"/emplois/{offer['id']}").text
    assert "<urlset" in site.get("/sitemap.xml").text
    assert "Sitemap:" in site.get("/robots.txt").text
    assert site.get("/profil").text == SHELL
