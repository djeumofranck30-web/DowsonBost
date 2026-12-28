"""Team of administrators, cost of the AI, journey of the candidates, testimonials, pay and skills."""

from __future__ import annotations


import pytest

from services import ai_costs, companies
from services.llm_usage import record_llm_usage
from services.offer_store import BOARD, replace_offers
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    OFFER,
    Session,
    admin,
    approved,
    candidate,
    client,
    company,
)
from tests.test_offer_store import board_offer

PASSWORD = "Secret123!"


def enter(client, admin, email, role):  # noqa: F811
    link = admin("POST", "/api/admin/team", {"email": email, "full_name": "Ana Lopes", "role": role})["link"]
    token = link.split("invitation=")[1]
    assert client.post("/api/admin/invitation", json={"token": token, "password": PASSWORD}).json() == {"email": email}
    assert client.post("/api/admin/invitation", json={"token": token, "password": PASSWORD}).status_code == 404
    signed = client.post("/api/admin/login", json={"email": email, "password": PASSWORD})
    assert signed.status_code == 200, signed.text
    session = Session.__new__(Session)
    session.client, session.headers = client, {"Authorization": f"Bearer {signed.json()['access_token']}"}
    return session


@pytest.mark.parametrize(
    ("role", "opened", "closed"),
    [
        ("support", ["/users", "/support/conversations"], ["/companies", "/reports", "/costs", "/team", "/statistics"]),
        ("moderation", ["/users", "/companies", "/reports", "/offers/checking", "/testimonials"], ["/costs", "/team", "/support/conversations"]),
        ("reading", ["/statistics", "/costs", "/journey", "/fairness"], ["/users", "/companies", "/team", "/reports"]),
        ("manager", ["/users", "/costs", "/support/conversations"], ["/team"]),
    ],
)
def test_each_role_opens_its_part(client, admin, company, role, opened, closed):  # noqa: F811
    member = enter(client, admin, f"{role}@example.com", role)
    for path in opened:
        member("GET", f"/api/admin{path}")
    for path in closed:
        member("GET", f"/api/admin{path}", code=403)
    home = member("GET", "/api/admin/overview")
    assert home["viewer"]["role"] == role and "team" not in home["viewer"]["tabs"]
    assert bool(home["companies"]) == (role in ("moderation", "manager"))
    member("DELETE", "/api/admin/users/1", code=404 if role == "manager" else 403) if role != "manager" else None
    member("PUT", "/api/admin/costs", {"prices": {}, "dollars": 1, "budget": 0}, code=200 if role == "manager" else 403)


def test_a_role_changed_or_removed_closes_the_session(client, admin):  # noqa: F811
    member = enter(client, admin, "ana@example.com", "support")
    admin("PUT", "/api/admin/team", {"email": "ana@example.com", "role": "reading"})
    member("GET", "/api/admin/overview", code=401)
    admin("POST", "/api/admin/team/remove", {"email": "ana@example.com"})
    assert client.post("/api/admin/login", json={"email": "ana@example.com", "password": PASSWORD}).status_code == 401
    assert [one["role"] for one in admin("GET", "/api/admin/team")["members"]] == ["owner"]
    admin("POST", "/api/admin/team", {"email": "boss@example.com", "role": "support"}, code=400)
    admin("POST", "/api/admin/team", {"email": "x@example.com", "role": "owner"}, code=400)


def test_costs_in_euros(admin, monkeypatch):  # noqa: F811
    record_llm_usage(provider="gemini", model="gemini-2.5-flash", prompt_tokens=1_000_000, completion_tokens=200_000)
    record_llm_usage(provider="gemini", model="new-model", prompt_tokens=10, completion_tokens=10)
    found = admin("GET", "/api/admin/costs")
    assert found["month"]["euros"] == pytest.approx((0.30 + 0.5) / 1.07) and found["month"]["unpriced"] == 1
    assert len(found["days"]) == 30 and len(found["months"]) == 12
    body = {"prices": {"gemini-2.5-flash": [1, 5], "new-model": [0, 0]}, "dollars": 1, "budget": 1.5}
    after = admin("PUT", "/api/admin/costs", body)
    assert after["month"]["euros"] == pytest.approx(2.0) and after["month"]["unpriced"] == 0
    admin("PUT", "/api/admin/costs", {**body, "dollars": 0}, code=400)
    mails = []
    monkeypatch.setattr(companies, "send_mail", lambda *args, **_: mails.append(args) or True)
    assert ai_costs.run_budget_alert() == "told" and ai_costs.run_budget_alert() == "ok"
    assert mails[0][3] == "ai_budget"


def test_journey(client, admin, candidate, approved):  # noqa: F811
    client.post("/auth/register", json={**CANDIDATE, "email": "idle@example.com"})
    offer = approved("POST", "/company/offers", OFFER)
    candidate("POST", f"/company-offers/{offer['id']}/apply", {"message": "", "agreed": True})
    [application] = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    approved("PATCH", f"/company/applications/{application['id']}", {"status": "hired"})
    found = admin("GET", "/api/admin/journey?days=30")
    # Hired without an interview nor an analysis: the steps before count this person too.
    assert [step["people"] for step in found["steps"]] == [2, 1, 1, 1, 1, 1]
    assert found["steps"][1]["of_before"] == 50.0 and found["students"][0]["people"] == 0


def test_testimonials(client, admin, approved):  # noqa: F811
    text = "Nous avons trouvé deux apprentis en trois semaines, sans agence."
    approved("PUT", "/me/testimonial", {"body": text, "job": "Gérante"}, code=400)  # no agreement
    approved("PUT", "/me/testimonial", {"body": "Super", "agreed": True}, code=400)
    approved("PUT", "/me/testimonial", {"body": text, "job": "Gérante", "agreed": True})
    assert client.get("/testimonials").json() == {"testimonials": []}
    [waiting] = admin("GET", "/api/admin/testimonials")["testimonials"]
    admin("POST", f"/api/admin/testimonials/{waiting['id']}", {"accepted": True})
    [shown] = client.get("/testimonials").json()["testimonials"]
    assert (shown["body"], shown["organisation"], shown["kind"]) == (text, "Acme", "company") and "id" not in shown
    approved("PUT", "/me/testimonial", {"body": text + " Merci.", "agreed": True})  # looked at again
    assert client.get("/testimonials").json() == {"testimonials": []}
    approved("DELETE", "/me/testimonial")
    assert approved("GET", "/me/testimonial") == {"testimonial": None}


def test_salaries(candidate, approved, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    assert candidate("GET", "/me/salaries?title=Comptable")["figures"] is None
    replace_offers("lever:acme", BOARD, "Acme", [
        board_offer(str(number), "Comptable", location="Lyon, France" if number < 4 else "Paris, France",
                    company=f"C{number}", description=f"Salaire : {30 + number} 000 € par an")
        for number in range(8)
    ])
    paris = candidate("GET", "/me/salaries?title=Comptable&place=Paris")
    assert (paris["scope"], paris["figures"]["offers"]) == ("country", 8)  # four offers in Paris are too few
    assert paris["figures"]["median"] == pytest.approx(33_500, abs=100)
    assert candidate("GET", "/me/salaries?title=Boulanger")["figures"] is None


def test_skills_to_learn(candidate, approved, admin):  # noqa: F811
    skills = [["Python", "Docker"], ["Python", "Kubernetes"], ["Docker", "Kubernetes"], ["docker"], ["Python"]]
    for number, wanted in enumerate(skills):
        approved("POST", "/company/offers", {**OFFER, "title": f"Développeur Python {number}", "required_skills": wanted, "preferred_skills": []})
    found = candidate("GET", "/me/skills-to-learn?title=Développeur Python")
    assert found["offers"] == 5
    names = {line["skill"].lower(): line["offers"] for line in [*found["missing"], *found["known"]]}
    assert names == {"python": 3, "docker": 3, "kubernetes": 2}
    assert "python" in [line["skill"].lower() for line in found["known"]]
