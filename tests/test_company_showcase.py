"""Page of a company: video, culture, posts, views, and the candidates who follow it."""

from __future__ import annotations

import pytest

from services.company_showcase import read_video
from tests.test_company_api import (  # noqa: F401 - fixtures
    CANDIDATE,
    COMPANY,
    OFFER,
    Session,
    admin,
    approved,
    candidate,
    client,
    company,
    offer_mails,
    picture,
    send_picture,
    stored_pictures,
)
from tests.test_reports import REASONING

NEWS = {"kind": "news", "title": "Un nouvel atelier", "body": "Nous ouvrons à Lyon."}
TESTIMONIAL = {"kind": "testimonial", "title": "Léa", "detail": "Mécanicienne", "body": "Une bonne équipe.", "consent": True}


@pytest.mark.parametrize(
    ("url", "player"),
    [
        ("https://www.youtube.com/watch?app=desktop&v=dQw4w9WgXcQ&t=3", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1&rel=0"),
        ("https://youtu.be/dQw4w9WgXcQ?si=abc", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1&rel=0"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1&rel=0"),
        ("https://vimeo.com/123456789", "https://player.vimeo.com/video/123456789?autoplay=1&dnt=1"),
        ("https://vimeo.com/123456789/abcdef1234", "https://player.vimeo.com/video/123456789?autoplay=1&dnt=1&h=abcdef1234"),
        ("https://www.dailymotion.com/video/x8abcde", "https://www.dailymotion.com/embed/video/x8abcde?autoplay=1"),
        ("https://dai.ly/x8abcde", "https://www.dailymotion.com/embed/video/x8abcde?autoplay=1"),
        ("https://evil.example/youtube.com/watch?v=dQw4w9WgXcQ", None),
        ("https://www.youtube.com/@acme", None),
        ("https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ", None),
        ("javascript:alert(1)//youtu.be/dQw4w9WgXcQ", None),
    ],
)
def test_only_known_video_sites_are_played(url, player):
    assert (read_video(url) or {}).get("player") == player


def test_page_texts_and_video(client, approved):
    path = f"/companies/{approved.user['id']}"
    empty = client.get(path).json()["company"]
    assert (empty["culture"], empty["video"], empty["posts"]) == ("", None, [])

    page = {"video_url": "youtu.be/dQw4w9WgXcQ", "culture": " Entraide ", "commitment_environment": "Vélos réparés"}
    approved("PUT", "/company/page", page)
    shown = client.get(path).json()["company"]
    assert (shown["culture"], shown["commitment_environment"], shown["commitment_social"]) == ("Entraide", "Vélos réparés", "")
    assert shown["video"]["provider"] == "YouTube"
    approved("PUT", "/company/page", {**page, "video_url": "https://example.com/film.mp4"}, code=400)

    # The form of the legal details leaves the page as it is.
    approved("PUT", "/company", {**COMPANY, "city": "Lyon"})
    assert client.get(path).json()["company"]["culture"] == "Entraide"


def test_posts_belong_to_their_company(client, approved, candidate):
    path = f"/companies/{approved.user['id']}"
    image = send_picture(approved, "POST", "/company/offer-images", picture())["image"]
    approved("POST", "/company/posts", {**NEWS, "image": image})
    approved("POST", "/company/posts", {**TESTIMONIAL, "consent": False}, code=400)
    approved("POST", "/company/posts", TESTIMONIAL)
    approved("POST", "/company/posts", {**NEWS, "kind": "advert"}, code=400)
    approved("POST", "/company/posts", {**NEWS, "body": " "}, code=400)
    candidate("POST", "/company/posts", NEWS, code=403)

    testimonial, news = client.get(path).json()["company"]["posts"]
    assert (news["title"], news["image"], testimonial["detail"]) == (NEWS["title"], image, "Mécanicienne")

    assert client.post("/auth/register-company", json={**COMPANY, "email": "autre@acme.fr"}).status_code == 200
    other = Session(client, "autre@acme.fr")
    other("PUT", f"/company/posts/{news['id']}", NEWS, code=404)
    other("DELETE", f"/company/posts/{news['id']}", code=404)
    other("POST", "/company/posts", {**NEWS, "image": image}, code=400)

    approved("PUT", f"/company/posts/{news['id']}", {**TESTIMONIAL}, code=400)  # the kind stays
    approved("PUT", f"/company/posts/{news['id']}", {**NEWS, "title": "Deux ateliers"})
    assert client.get(path).json()["company"]["posts"][1]["title"] == "Deux ateliers"
    assert stored_pictures() == 0
    approved("DELETE", f"/company/posts/{news['id']}")
    assert [post["kind"] for post in client.get(path).json()["company"]["posts"]] == ["testimonial"]


def test_posts_have_a_limit_for_each_kind(approved, monkeypatch):
    monkeypatch.setattr("services.company_showcase.COMPANY_MAX_POSTS", 1)
    approved("POST", "/company/posts", NEWS)
    approved("POST", "/company/posts", NEWS, code=400)
    approved("POST", "/company/posts", TESTIMONIAL)


def test_administrator_takes_a_post_down_and_puts_it_back(client, admin, approved, monkeypatch):
    from services import reports

    sent = []
    monkeypatch.setattr(reports, "_mail", lambda *values: sent.append(values))
    image = send_picture(approved, "POST", "/company/offer-images", picture())["image"]
    approved("POST", "/company/posts", {**NEWS, "image": image})
    listed = admin("GET", "/api/admin/companies")["companies"][0]
    assert listed["posts"] == 1 and {"token": image, "kind": "post", "title": NEWS["title"]} in listed["images"]
    [post] = admin("GET", f"/api/admin/companies/{approved.user['id']}/posts")["posts"]

    shown = lambda: client.get(f"/companies/{approved.user['id']}").json()["company"]["posts"]  # noqa: E731
    path = "/api/admin/restrictions"
    body = {"kind": "post", "target_id": str(post["id"]), "measure": "post", **REASONING}
    approved("POST", path, body, code=403)
    report = admin("POST", path, body)["reports"][0]
    admin("POST", path, body, code=404)
    assert shown() == [] and len(sent) == 1
    assert REASONING["explanation"] in approved("GET", "/api/support/messages")["messages"][-1]["body"]
    assert approved("GET", "/company/page")["company"]["posts"] == []
    approved("PUT", f"/company/posts/{post['id']}", NEWS)  # changing it does not put it back
    assert shown() == [] and approved("GET", "/company")["company"]["posts"][0]["removed"] is True
    admin("POST", f"/api/admin/reports/{report['id']}/restore")
    assert len(shown()) == 1
    admin("POST", path, {**body, "target_id": "999"}, code=404)


def test_page_views_are_told_to_the_company_only(client, admin, approved, candidate):
    path = f"/companies/{approved.user['id']}"
    offer = approved("POST", "/company/offers", OFFER)["id"]
    for agent in ("Firefox/140.0", "Firefox/140.0", "Googlebot/2.1"):
        assert client.post(f"{path}/view", headers={"User-Agent": agent}).status_code == 200
    client.post(f"/company-offers/{offer}/view", headers={"User-Agent": "Firefox/140.0"})
    figures = approved("GET", "/company")
    assert (figures["company"]["page_views"], figures["offers"][0]["views"]) == (1, 1)
    candidate("PUT", f"/me/followed-companies/{approved.user['id']}")
    page = client.get(path).text
    assert "page_views" not in page and "followers" not in page and "Jeanne" not in page


def test_follow_and_unfollow(client, admin, approved, candidate):
    path = f"/me/followed-companies/{approved.user['id']}"
    for _ in range(2):
        candidate("PUT", path)
    [followed] = candidate("GET", "/me/followed-companies")["companies"]
    assert (followed["name"], followed["online"]) == ("Acme", True)
    company_side = approved("GET", "/company")
    assert company_side["company"]["followers"] == 1 and "Jeanne" not in str(company_side)
    approved("PUT", path, code=403)
    candidate("PUT", "/me/followed-companies/999", code=404)

    admin("POST", f"/api/admin/companies/{approved.user['id']}/status", {"status": "refused"})
    assert candidate("GET", "/me/followed-companies")["companies"][0]["online"] is False
    candidate("DELETE", path)
    assert candidate("GET", "/me/followed-companies")["companies"] == []


@pytest.mark.parametrize("leaver", ["company", "candidate"])
def test_follows_go_away_with_either_account(approved, candidate, leaver):
    from auth import delete_user_account
    from database import connect
    from services.gdpr_export import export_user_data

    approved("POST", "/company/posts", NEWS)
    candidate("PUT", f"/me/followed-companies/{approved.user['id']}")
    assert export_user_data(candidate.user)["followed_companies"][0]["name"] == "Acme"
    assert export_user_data(approved.user)["company_posts"][0]["title"] == NEWS["title"]
    assert delete_user_account((approved if leaver == "company" else candidate).user["id"])[0]
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM company_follows").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM company_posts").fetchone()["n"] == (leaver == "candidate")


def test_followers_are_told_of_new_offers(approved, candidate, offer_mails):
    from database import connect
    from services.company_offer_alerts import run_due_company_offer_alerts

    def a_day_later():
        with connect() as conn:
            conn.execute(
                "UPDATE company_offers SET announced_at = '2020-01-01T00:00:00+00:00' WHERE announced_at IS NOT NULL"
            )
        return run_due_company_offer_alerts()

    cook = {**OFFER, "title": "Cuisinier", "required_skills": ["Cuisine"], "min_score": 90}
    candidate("PUT", f"/me/followed-companies/{approved.user['id']}")
    offer = approved("POST", "/company/offers", cook)
    assert run_due_company_offer_alerts() == {"offers": 1, "sent": 1, "failed": 0}
    [(email, subject, body)] = offer_mails
    assert email == "jeanne@example.com" and "que vous suivez" in subject
    assert f"/emplois/{offer['id']}-cuisinier\"" in body and "/alertes" in body

    # With the alert on offers that match too: one e-mail, the match first.
    candidate("PUT", "/me/company-alerts", {"enabled": True})
    approved("POST", "/company/offers", cook)
    match = approved("POST", "/company/offers", OFFER)
    assert a_day_later()["sent"] == 1
    _, subject, body = offer_mails[-1]
    assert "pour votre profil" in subject and body.index(f"/offres/{match['id']}\"") < body.index("cuisinier\"")

    candidate("DELETE", f"/me/followed-companies/{approved.user['id']}")
    approved("POST", "/company/offers", cook)
    assert a_day_later() == {"offers": 1, "sent": 0, "failed": 0}


def test_columns_are_added_to_an_older_database(approved):
    from database import connect
    from services.company_showcase import ensure_showcase_tables

    with connect() as conn:
        for column in ("culture", "video_url", "page_views"):
            conn.execute(f"ALTER TABLE companies DROP COLUMN {column}")
        ensure_showcase_tables(conn)
    assert approved("GET", "/company")["company"]["culture"] == ""


def test_news_reach_every_candidate_and_followed_companies_come_first(client, admin, approved, candidate):
    from database import connect

    for number in range(3):
        approved("POST", "/company/posts", {**NEWS, "title": f"Acme {number}"})
    approved("POST", "/company/posts", TESTIMONIAL)
    assert client.post("/auth/register-company", json={**COMPANY, "name": "Bois", "email": "autre@acme.fr"}).status_code == 200
    other = Session(client, "autre@acme.fr")
    other("POST", "/company/posts", {**NEWS, "title": "Bois"})
    titles = lambda: [item["title"] for item in candidate("GET", "/me/company-news")["news"]]  # noqa: E731
    assert titles() == ["Acme 2", "Acme 1"]  # two for each company, and nothing before the approval

    admin("POST", f"/api/admin/companies/{other.user['id']}/status", {"status": "approved"})
    assert titles() == ["Bois", "Acme 2", "Acme 1"]
    candidate("PUT", f"/me/followed-companies/{approved.user['id']}")
    assert titles() == ["Acme 2", "Acme 1", "Bois"]
    assert [item["followed"] for item in candidate("GET", "/me/company-news")["news"]] == [True, True, False]
    approved("GET", "/me/company-news", code=403)
    with connect() as conn:
        conn.execute("UPDATE company_posts SET created_at = '2020-01-01T00:00:00+00:00' WHERE title LIKE 'Acme%'")
        conn.execute("UPDATE company_posts SET removed = 1 WHERE title = 'Bois'")
    assert titles() == []


def test_figures_of_a_post_are_told_to_its_company_only(client, admin, approved, candidate):
    approved("POST", "/company/posts", NEWS)
    [post] = approved("GET", "/company")["company"]["posts"]
    path = f"/company-posts/{post['id']}"
    for agent in ("Firefox/140.0", "Firefox/140.0", "Googlebot/2.1"):
        assert client.post(f"{path}/view", headers={"User-Agent": agent}).status_code == 200
    candidate("POST", f"{path}/click")
    approved("POST", f"{path}/click", code=403)
    [post] = approved("GET", "/company")["company"]["posts"]
    assert (post["views"], post["clicks"]) == (1, 1)
    shown = client.get(f"/companies/{approved.user['id']}").json()["company"]["posts"][0]
    assert not {"views", "clicks"} & set(shown)
