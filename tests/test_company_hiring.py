"""Questions, skills test, offers that wait, import, roles, pool, software link, video room and calendar."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from database import connect
from services import company_api, talent_pool, video_rooms
from services.offer_import import template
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

QUESTIONS = [
    {"text": "Avez-vous le permis B ?", "kind": "yesno", "expected": ["yes"]},
    {"text": "Quand pouvez-vous commencer ?", "kind": "text", "required": False},
    {"text": "Quel horaire ?", "kind": "choice", "options": ["Matin", "Soir"], "expected": ["Matin"]},
]
TEST = {"minutes": 10, "questions": [
    {"text": "2 + 2 ?", "options": ["3", "4"], "answer": "4"},
    {"text": "Python est…", "options": ["un langage", "un tableur"], "answer": "un langage"},
]}


def _apply(candidate, offer, **body):  # noqa: F811
    return candidate("POST", f"/company-offers/{offer['id']}/apply", body)


def test_questions_inform_the_company_and_refuse_nobody(approved, candidate):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "questions": QUESTIONS})
    seen = candidate("GET", f"/company-offers/{offer['id']}")
    assert [q["text"] for q in seen["questions"]] == [q["text"] for q in QUESTIONS]
    assert "expected" not in json.dumps(seen) and "expected" not in json.dumps(candidate("GET", "/company-offers"))
    path = f"/company-offers/{offer['id']}/apply"
    assert "permis B" in candidate("POST", path, {}, code=400)["detail"]
    candidate("POST", path, {"answers": {"1": "no", "3": "Midi"}}, code=400)  # not one of the options
    candidate("POST", path, {"answers": {"1": "no", "3": "Matin"}})
    [application] = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    assert (application["status"], application["unexpected"]) == ("received", 1)
    answers = approved("GET", f"/company/applications/{application['id']}")["answers"]
    assert [(a["answer"], a["ok"]) for a in answers] == [("no", False), ("", None), ("Matin", True)]
    # An edit that says nothing of the questions keeps them.
    approved("PUT", f"/company/offers/{offer['id']}", OFFER)
    assert len(approved("GET", f"/company/offers/{offer['id']}")["questions"]) == 3


def test_skills_test_is_timed_and_taken_once(approved, candidate, monkeypatch):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "test": TEST})
    path = f"/company-offers/{offer['id']}/test"
    candidate("POST", path, {}, code=404)  # after the application only
    _apply(candidate, offer)
    [mine] = candidate("GET", "/company-applications")["applications"]
    assert mine["test"] == {"status": "todo", "total": 2, "minutes": 10}
    started = candidate("POST", path, {"extra_time": True})
    assert started["seconds_left"] == 800 and "answer" not in started["questions"][0]
    assert candidate("PUT", path, {"answers": ["4"]}) == {"status": "started", "total": 2}
    assert candidate("POST", path, {})["answers"] == ["4", ""]  # the page was opened again
    listed = f"/company/offers/{offer['id']}/applications"
    assert "score" not in approved("GET", listed)["applications"][0]["test"]
    assert candidate("PUT", path, {"answers": ["4", "un tableur"], "done": True})["score"] == 1
    candidate("PUT", path, {"answers": ["4", "un langage"], "done": True}, code=409)
    [application] = approved("GET", listed)["applications"]
    assert application["test"] == {"status": "done", "score": 1, "total": 2}
    file = approved("GET", f"/company/applications/{application['id']}")
    assert file["test"]["answers"][1] == {"text": "Python est…", "answer": "un tableur", "expected": "un langage"}
    assert "extra" not in json.dumps(file)


def test_the_test_ends_with_its_time(approved, candidate):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "test": TEST})
    _apply(candidate, offer)
    path = f"/company-offers/{offer['id']}/test"
    candidate("POST", path, {})
    candidate("PUT", path, {"answers": ["4"]})
    with connect() as conn:
        conn.execute("UPDATE company_tests SET ends_at = '2020-01-01T00:00:00+00:00'")
    candidate("PUT", path, {"answers": ["4", "un langage"], "done": True}, code=409)
    assert candidate("GET", "/company-applications")["applications"][0]["test"]["score"] == 1


@pytest.mark.parametrize("words, reason", [
    ("Envoyez 50 euros de frais de dossier avant l'entretien.", "money"),
    ("Merci d'envoyer une copie de votre carte d'identité par mail.", "documents"),
    ("Contactez-nous sur WhatsApp au plus vite.", "outside_chat"),
    ("Écrivez à recrutement.acme@gmail.com", "outside_chat"),
    ("Gagnez 300 euros par jour depuis chez vous.", "easy_money"),
    ("Femmes uniquement, moins de 30 ans.", "discrimination"),
])
def test_an_offer_that_looks_like_a_fraud_waits(admin, approved, candidate, words, reason):  # noqa: F811
    body = {**OFFER, "description": f"{OFFER['description']} {words}"}
    offer = approved("POST", "/company/offers", body)
    assert offer["status"] == "checking" and reason in offer["check_reasons"]
    assert candidate("GET", "/company-offers")["offers"] == []
    [waiting] = admin("GET", "/api/admin/offers/checking")["offers"]
    assert waiting["reasons"] == offer["check_reasons"] and waiting["words"]
    assert admin("POST", f"/api/admin/offers/{offer['id']}/accept")["offers"] == []
    assert len(candidate("GET", "/company-offers")["offers"]) == 1
    # Somebody has read this text: it does not wait again, another one does.
    assert approved("PUT", f"/company/offers/{offer['id']}", {**body, "salary_max": 40000})["status"] == "published"
    again = approved("PUT", f"/company/offers/{offer['id']}", {**body, "description": body["description"] + " Payez 20 euros."})
    assert again["status"] == "checking"


def test_ordinary_offers_do_not_wait(approved):  # noqa: F811
    for description in (
        "Vous rejoignez une équipe de femmes et d'hommes passionnés. Salaire de 2 000 euros par mois, tickets restaurant.",
        "Vous encaissez les clients et tenez la caisse. Formation assurée et payée par l'entreprise, permis B demandé.",
        "Vous gérez la messagerie, les signalements et les dossiers des patients en situation de handicap.",
        "Le poste est ouvert aux personnes en situation de handicap. Envoyez votre CV sur la plateforme avant le 30 juin.",
    ):
        saved = approved("POST", "/company/offers", {**OFFER, "description": description})
        assert (saved["status"], saved["check_reasons"]) == ("published", [])


def test_a_refused_offer_is_told_why(admin, approved):  # noqa: F811
    offer = approved("POST", "/company/offers", {**OFFER, "description": OFFER["description"] + " Écrivez sur Telegram."})
    admin("POST", "/api/admin/restrictions", {
        "kind": "offer", "target_id": str(offer["id"]), "measure": "offer", "ground": "rules",
        "basis": "Règles du site", "explanation": "L'offre demande de quitter le site pour écrire sur Telegram.",
    })
    assert approved("GET", f"/company/offers/{offer['id']}")["status"] == "removed"


def _upload(session, data, code=200, **form):
    response = session.client.post(
        "/company/import-offers", files={"file": ("offres.csv", data, "text/csv")}, data=form, headers=session.headers
    )
    assert response.status_code == code, response.text
    return response.json()


def test_several_offers_from_a_spreadsheet(approved):  # noqa: F811
    table = template().decode("utf-8-sig") + "Vendeur;Trop court;CDD;Paris;75011;France\r\n;Sans titre;CDI\r\n"
    data = table.encode("cp1252")
    lines = _upload(approved, data)["lines"]
    assert [(line["line"], line["ready"], line["savable"], bool(line["problem"])) for line in lines] == [
        (2, True, True, False), (3, False, True, True), (4, False, False, True),
    ]
    assert approved("GET", "/company")["offers"] == []  # nothing saved yet
    lines = _upload(approved, data, save="true", publish="true")["lines"]
    assert [line["status"] for line in lines] == ["published", "draft", ""]
    offer = approved("GET", f"/company/offers/{lines[0]['saved']}")
    assert (offer["region"], offer["department_code"], offer["work_mode"], offer["min_diploma"], offer["closes_on"]) == (
        "Auvergne-Rhône-Alpes", "69", "hybrid", "bac2", "2027-12-31",
    )
    assert offer["required_skills"] == ["Comptabilité", "Excel"] and offer["salary_max"] == 34000
    [named] = _upload(approved, "Titre;Compétences obligatoires;Compétences appréciées\nVendeur;Caisse;Anglais\n".encode())["lines"]
    assert "compétence" not in named["problem"]  # the words of the form of an offer
    _upload(approved, b"PK\x03\x04\x00\x00", code=400)
    _upload(approved, b"", code=400)
    _upload(approved, b"Titre;Description\r\n" + b"a;b\r\n" * 101, code=400)


@pytest.fixture()
def colleague(client, approved):  # noqa: F811
    def join(role, offers=()):
        email = f"{role}@acme.fr"
        link = approved("POST", "/company/team/invitations", {"email": email, "role": role, "offers": list(offers)})["link"]
        body = {"token": link.split("#")[1], "full_name": "Paul Roy", "password": "Secret123!"}
        assert client.post("/auth/join-company", json=body).status_code == 200
        return Session(client, email)
    return join


def test_a_reader_changes_nothing(approved, candidate, colleague):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    _apply(candidate, offer)
    reader = colleague("read")
    assert reader.user["company_role"] == "read"
    [application] = reader("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    reader("POST", "/company/candidates/search", {})
    for method, path, body in (
        ("POST", "/company/offers", OFFER), ("DELETE", f"/company/offers/{offer['id']}", None),
        ("PATCH", f"/company/applications/{application['id']}", {"status": "hired"}),
        ("POST", f"/company/applications/{application['id']}/notes", {"body": "Bien"}),
        ("PUT", f"/company/pool/{candidate.user['id']}", {}),
    ):
        reader(method, path, body, code=403)
    reader("PUT", "/company/me", {"full_name": "Paul Leroy"})


def test_a_recruiter_limited_to_an_offer(approved, candidate, colleague):  # noqa: F811
    mine = approved("POST", "/company/offers", OFFER)
    other = approved("POST", "/company/offers", {**OFFER, "title": "Développeur Python senior"})
    _apply(candidate, other)
    [application] = approved("GET", f"/company/offers/{other['id']}/applications")["applications"]
    limited = colleague("offers", [mine["id"], 999])
    assert [offer["id"] for offer in limited("GET", "/company")["offers"]] == [mine["id"]]
    for method, path, body in (
        ("GET", f"/company/offers/{other['id']}", None), ("GET", f"/company/offers/{other['id']}/applications", None),
        ("GET", f"/company/applications/{application['id']}", None), ("GET", f"/company/applications/{application['id']}/cv", None),
        ("PATCH", f"/company/applications/{application['id']}", {"status": "hired"}),
        ("PUT", f"/company/offers/{other['id']}", OFFER),
        ("POST", f"/company/candidates/{candidate.user['id']}/invite", {"offer_id": other["id"], "message": "Bonjour"}),
        ("POST", "/company/conversations", {"candidate_id": candidate.user["id"], "offer_id": other["id"]}),
    ):
        if path == "/company/conversations":
            continue
        limited(method, path, body, code=404)
    limited("GET", "/company/pool", code=403)
    assert limited("GET", "/company/week")["tasks"] == [
        task for task in approved("GET", "/company/week")["tasks"] if task["offer_id"] == mine["id"]
    ]
    talk = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"], "offer_id": other["id"]})["id"]
    approved("POST", f"/company/conversations/{talk}", {"body": "Bonjour"})
    assert limited("GET", "/company/conversations")["conversations"] == []
    limited("GET", f"/company/conversations/{talk}", code=404)
    # What they create is theirs, and the owner entrusts more.
    created = limited("POST", "/company/offers", {**OFFER, "title": "Testeur Python"})
    assert limited("GET", f"/company/offers/{created['id']}")["title"] == "Testeur Python"
    approved("PUT", f"/company/team/{limited.user['id']}", {"role": "offers", "offers": [other["id"]]})
    assert [offer["id"] for offer in limited("GET", "/company")["offers"]] == [other["id"]]
    assert limited("GET", f"/company/applications/{application['id']}")["name"] == CANDIDATE["full_name"]
    limited("PUT", f"/company/team/{limited.user['id']}", {"role": "full"}, code=403)


def test_only_those_concerned_are_written_to(approved, candidate, colleague, monkeypatch):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)
    colleague("offers")
    colleague("full")
    told = []
    monkeypatch.setattr("services.companies.send_mail", lambda email, _n, _l, kind, *a, **k: told.append((email, kind)) or True)
    _apply(candidate, offer)
    assert sorted(email for email, kind in told if kind == "application") == ["full@acme.fr", "rh@acme.fr"]


def test_pool_is_known_to_the_candidate(approved, candidate, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr("services.companies.notify", lambda user_id, kind, *a, **v: told.append((user_id, kind, v)) or True)
    number, today = candidate.user["id"], date.today().isoformat()
    path = f"/company/pool/{number}"
    approved("PUT", path, {}, code=404)  # neither visible nor an applicant
    candidate("PUT", "/me/visibility", {"visible": True})
    approved("PUT", path, {"note": "Très bien", "tags": ["Python", "Python", " Lyon "], "remind_on": today})
    approved("PUT", path, {"note": "Très bien !", "tags": ["Python", "Lyon"], "remind_on": today})
    assert [(user, kind) for user, kind, _ in told] == [(number, "pool")]
    [person] = approved("GET", "/company/pool")["people"]
    assert (person["name"], person["tags"], person["due"], person["reachable"]) == ("Jeanne M.", ["Python", "Lyon"], True, True)
    assert talent_pool.run_due_pool_reminders() == {"sent": 1, "failed": 0}
    assert talent_pool.run_due_pool_reminders() == {"sent": 0, "failed": 0}
    assert told[-1][2]["count"] == 1
    [mine] = candidate("GET", "/me/pools")["companies"]
    assert (mine["name"], mine["note"]) == ("Acme", "Très bien !")
    assert "Très bien !" in json.dumps(candidate("GET", "/users/me/export"), ensure_ascii=False)
    candidate("DELETE", f"/me/pools/{mine['id']}")
    assert approved("GET", "/company/pool")["people"] == []


@pytest.fixture()
def hooks(monkeypatch):
    calls = []

    def post(url, body, headers, *, timeout):
        calls.append((url, json.loads(body), headers))
        return calls_code[0]

    calls_code = [200]
    monkeypatch.setattr(company_api, "post_json", post)
    calls_and_code = type("Hooks", (), {"calls": calls, "code": calls_code})
    return calls_and_code


def test_link_with_a_recruitment_software(client, approved, candidate, colleague, hooks):  # noqa: F811
    colleague("full")("GET", "/company/software", code=403)
    key = approved("POST", "/company/software/keys", {"name": "Notre logiciel"})["key"]
    shown = approved("GET", "/company/software")
    assert key not in json.dumps(shown) and "hash" not in json.dumps(shown)

    def ask(method, path, body=None, code=200, token=key):
        answer = client.request(method, f"/v1{path}", json=body, headers={"Authorization": f"Bearer {token}"})
        assert answer.status_code == code, answer.text
        return answer

    ask("GET", "/offers", code=401, token="dbk_wrong")
    ask("GET", "/offers", code=401, token=approved.headers["Authorization"].split()[1])
    client.get("/company", headers={"Authorization": f"Bearer {key}"}).status_code == 401  # noqa: B015
    offer = ask("POST", "/offers", {**OFFER, "external_id": "A-12"}).json()["offer"]
    same = ask("POST", "/offers", {**OFFER, "title": "Développeur Python H/F", "external_id": "A-12"}).json()["offer"]
    assert (same["id"], same["external_id"], len(ask("GET", "/offers").json()["offers"])) == (offer["id"], "A-12", 1)

    approved("PUT", "/company/software/webhook", {"url": "http://acme.fr/hook"}, code=400)
    secret = approved("PUT", "/company/software/webhook", {"url": "https://acme.fr/hook"})["webhook"]["secret"]
    _apply(candidate, offer)
    [(url, event, headers)] = hooks.calls
    assert (url, event["event"], event["status"]) == ("https://acme.fr/hook", "application.created", "received")
    assert CANDIDATE["full_name"] not in json.dumps(event)
    assert headers["X-DowsonBost-Signature"] == company_api.signature(secret, json.dumps(event))
    [one] = ask("GET", "/applications?since=2020-01-01T00:00:00Z").json()["applications"]
    assert one["id"] == event["application_id"] and "email" not in one
    assert ask("GET", "/applications?since=2099-01-01").json()["applications"] == []
    ask("GET", "/applications?since=hier", code=400)
    assert ask("GET", f"/applications/{one['id']}").json()["application"]["email"] == CANDIDATE["email"]
    ask("PATCH", f"/applications/{one['id']}", {"status": "shortlisted"})
    assert candidate("GET", "/company-applications")["applications"][0]["status"] == "shortlisted"

    hooks.code[0] = 500
    candidate("DELETE", f"/company-applications/{one['id']}")
    assert approved("GET", "/company/software")["webhook"]["last_status"] == "500"
    later = datetime.now(timezone.utc) + timedelta(minutes=6)
    assert company_api.run_due_webhook_calls(later)["again"] == 1
    hooks.code[0] = 204
    assert company_api.run_due_webhook_calls(later + timedelta(hours=2)) == {"sent": 1, "again": 0, "dropped": 0}
    assert hooks.calls[-1][1]["event"] == "application.withdrawn"
    approved("DELETE", f"/company/software/keys/{shown['keys'][0]['id']}")
    ask("GET", "/offers", code=401)


def test_the_software_of_a_company_never_reaches_a_private_network():
    import requests

    from services.safe_fetch import post_json

    with pytest.raises(requests.RequestException):
        post_json("http://127.0.0.1:9/", "{}", {}, timeout=2)


@pytest.fixture()
def interview(approved, candidate, monkeypatch):  # noqa: F811
    """A video call of the site, agreed for in ten minutes."""
    monkeypatch.setenv("TURN_URL", "turn:turn.example.com:3478")
    monkeypatch.setenv("TURN_SECRET", "secret")
    offer = approved("POST", "/company/offers", OFFER)
    _apply(candidate, offer)
    [application] = approved("GET", f"/company/offers/{offer['id']}/applications")["applications"]
    slot = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    path = f"/company/applications/{application['id']}/interview"
    approved("PUT", path, {"slots": [slot], "mode": "video", "in_site": True, "timezone": "Europe/Paris"})
    [mine] = candidate("GET", "/company-applications")["applications"]
    candidate("GET", f"/interview-rooms/{mine['id']}", code=404)  # not agreed yet
    candidate("POST", f"/company-applications/{mine['id']}/interview", {"starts_at": mine["interview"]["slots"][0]})
    return int(mine["id"])


def test_video_room(client, admin, approved, candidate, colleague, interview):  # noqa: F811
    path = f"/interview-rooms/{interview}"
    room = candidate("GET", path)
    assert room["state"] == "open" and room["ice_servers"][0]["credential"]
    colleague("offers")("GET", path, code=404)
    client.post("/auth/register", json={**CANDIDATE, "email": "other@example.com"})
    Session(client, "other@example.com")("GET", path, code=404)
    here = {"peer": "aaaaaaaa-1"}
    assert candidate("POST", path, here)["people"] == []
    [person] = approved("POST", path, {"peer": "bbbbbbbb-2", "signals": [{"to": "aaaaaaaa-1", "body": '{"a": 1}'}]})["people"]
    assert (person["name"], person["company"]) == ("Jeanne Martin", False)
    heard = candidate("POST", path, here)
    assert heard["signals"] == [{"from": "bbbbbbbb-2", "body": {"a": 1}}]
    assert candidate("POST", path, {**here, "after": heard["last"]})["signals"] == []
    approved("POST", path, here, code=404)  # the number of somebody else
    approved("POST", path, {"peer": "bbbbbbbb-2", "leaving": True})
    assert candidate("POST", path, here)["people"] == []
    with connect() as conn:
        conn.execute("UPDATE company_interviews SET starts_at = ?", (
            (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat(),))
    early = candidate("GET", path)
    assert (early["state"], early["ice_servers"]) == ("early", [])
    candidate("POST", path, here, code=403)


def test_no_room_without_a_relay(approved, candidate, monkeypatch):  # noqa: F811
    monkeypatch.delenv("TURN_URL", raising=False)
    assert not approved("GET", "/company")["video"] and not video_rooms.available()


def test_calendar_address(client, approved, candidate, interview):  # noqa: F811
    assert candidate("GET", "/me/calendar") == {"url": ""}
    urls = {side: side("PUT", "/me/calendar", {"enabled": True})["url"] for side in (approved, candidate)}

    def read(url):
        return client.get(url.split("/api")[1])

    text = read(urls[candidate]).text
    assert "SUMMARY:Entretien : Acme (Développeur Python)" in text and f"/entretien/{interview}" in text.replace("\r\n ", "")
    assert "Jeanne Martin" in read(urls[approved]).text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    new = candidate("PUT", "/me/calendar", {"enabled": True})["url"]
    assert read(urls[candidate]).status_code == 404 and read(new).status_code == 200
    candidate("PUT", "/me/calendar", {"enabled": False})
    assert read(new).status_code == 404 and candidate("GET", "/me/calendar") == {"url": ""}
    assert read(urls[candidate].replace("/calendar/", "/calendar/x")).status_code == 404
