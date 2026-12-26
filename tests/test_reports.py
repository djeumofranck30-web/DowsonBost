"""Reported contents: who can report, what the administrator decides, and what each side is told."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401

VISITOR = {"name": "Paul Roy", "email": "paul@example.com"}
REPORT = {"reason": "scam", "details": "L'annonce demande de payer 200 euros avant l'entretien.", "good_faith": True}
REASONING = {"ground": "rules", "basis": "Pas de paiement demandé", "explanation": "L'offre demande un paiement."}


@pytest.fixture()
def mails(monkeypatch):
    from services import reports

    sent = []
    monkeypatch.setattr(reports, "_mail", lambda email, *rest: sent.append((email, rest[2], " ".join(rest[3]))))
    return sent


@pytest.fixture()
def offer(approved):  # noqa: F811
    return approved("POST", "/company/offers", OFFER)


def send(client, target, code=200, **change):  # noqa: F811
    response = client.post("/reports", json={"kind": "offer", "target_id": str(target), **REPORT, **VISITOR, **change})
    assert response.status_code == code, response.text
    return response.json()


def test_visitor_reports_an_offer_and_the_administrator_removes_it(client, admin, approved, offer, mails):  # noqa: F811
    first = send(client, offer["id"])["reference"]
    assert [email for email, *_ in mails] == ["paul@example.com", "boss@example.com"]
    assert first in mails[0][1]
    assert send(client, offer["id"])["reference"] == first  # sent twice: one report
    assert len(mails) == 2
    second = send(client, offer["id"], name="Zoé Blin", email="zoe@example.com")["reference"]
    mails.clear()

    shown = admin("GET", "/api/admin/overview")["reports"]
    assert [r["status"] for r in shown] == ["open", "open"]
    assert (shown[0]["author_name"], shown[0]["excerpt"]) == ("Acme", OFFER["description"])
    path = f"/api/admin/reports/{shown[0]['id']}"
    admin("POST", f"{path}/decision", {"outcome": "removed", **REASONING, "measure": "suspend"}, code=400)
    admin("POST", f"{path}/decision", {"outcome": "removed", "measure": "offer", "ground": "law"}, code=400)
    assert client.get(f"/public-offers/{offer['id']}").status_code == 200

    done = admin("POST", f"{path}/decision", {"outcome": "removed", "measure": "offer", **REASONING})["reports"]
    assert {(r["reference"], r["status"], r["can_restore"]) for r in done} == {
        (first, "removed", True), (second, "removed", True)
    }
    assert client.get(f"/public-offers/{offer['id']}").status_code == 404
    admin("POST", f"{path}/decision", {"outcome": "kept", **REASONING}, code=409)

    # The company knows why, in its support chat and by e-mail, but not who reported.
    assert sorted(email for email, *_ in mails) == ["paul@example.com", "rh@acme.fr", "zoe@example.com"]
    statement = approved("GET", "/api/support/messages")["messages"][-1]["body"]
    for text in (OFFER["title"], REASONING["basis"], REASONING["explanation"], "saisir la justice"):
        assert text in statement
    assert "Paul" not in statement
    assert approved("GET", f"/company/offers/{offer['id']}")["status"] == "removed"
    approved("PUT", f"/company/offers/{offer['id']}", OFFER, code=403)

    # It complains, and the offer comes back.
    mails.clear()
    back = admin("POST", f"{path}/restore")["reports"]
    assert {r["status"] for r in back} == {"restored"}
    assert client.get(f"/public-offers/{offer['id']}").status_code == 200
    assert len(mails) == 3
    admin("POST", f"{path}/restore", code=409)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"good_faith": False}, 400),
        ({"details": "Bof"}, 400),
        ({"reason": "autre"}, 400),
        ({"email": ""}, 400),
        ({"name": ""}, 400),
        ({"kind": "image"}, 404),
        ({"kind": "message", "target_id": "1"}, 404),
        ({"target_id": "999"}, 404),
        ({"target_id": "1 OR 1"}, 404),
        ({"reason": "child_abuse", "name": "", "email": ""}, 200),  # the only one without a name
    ],
)
def test_what_a_report_needs(client, offer, mails, change, code):  # noqa: F811
    send(client, offer["id"], code, **change)


def test_reports_are_limited(client, offer, mails):  # noqa: F811
    for number in range(10):
        send(client, offer["id"], email=f"p{number}@example.com")
    send(client, offer["id"], 429, email="p11@example.com")


def test_kept_content_answers_one_report_only(client, admin, approved, offer, mails):  # noqa: F811
    send(client, offer["id"])
    send(client, offer["id"], reason="hate")
    urgent, other = admin("GET", "/api/admin/reports")["reports"]
    assert (urgent["reason"], urgent["urgent"], other["urgent"]) == ("hate", True, False)
    mails.clear()
    path = f"/api/admin/reports/{urgent['id']}/decision"
    admin("POST", path, {"outcome": "kept"}, code=400)
    admin("POST", path, {"outcome": "kept", "explanation": "Le texte ne vise personne."})
    assert [(email, "Le texte ne vise personne." in text) for email, _, text in mails] == [("paul@example.com", True)]
    assert [r["status"] for r in admin("GET", "/api/admin/reports")["reports"]] == ["open", "kept"]


def test_message_is_reported_by_the_person_who_received_it(client, admin, approved, candidate, offer, mails):  # noqa: F811
    candidate("PUT", "/me/visibility", {"visible": True})
    space = approved("POST", "/company/conversations", {"candidate_id": candidate.user["id"]})["id"]
    approved("POST", f"/company/conversations/{space}", {"body": "Envoyez votre numéro de carte."})
    message = candidate("GET", f"/me/company-conversations/{space}")["messages"][0]
    body = {"kind": "message", "target_id": str(message["id"]), **REPORT}
    approved("POST", "/reports", body, code=400)  # its own
    assert client.post("/reports", json={**body, **VISITOR}).status_code == 404
    candidate("POST", "/reports", body)
    assert mails[0][0] == "jeanne@example.com"

    row = admin("GET", "/api/admin/reports")["reports"][0]
    assert row["excerpt"] == "Envoyez votre numéro de carte."
    path = f"/api/admin/reports/{row['id']}"
    admin("POST", f"{path}/decision", {"outcome": "removed", "measure": "message", **REASONING})
    for person, base in ((candidate, "/me/company-conversations"), (approved, "/company/conversations")):
        assert "carte" not in str(person("GET", f"{base}/{space}")) + str(person("GET", base))
        assert person("GET", f"{base}/{space}")["messages"][0]["removed"] is True
    assert candidate("GET", "/users/me/export")["reports"][0]["status"] == "removed"
    admin("POST", f"{path}/restore")
    assert "carte" in candidate("GET", f"/me/company-conversations/{space}")["messages"][0]["body"]


def test_company_page_text_then_suspension(client, admin, approved, offer, mails):  # noqa: F811
    from services.companies import get_company
    from tests.test_company_api import COMPANY

    company_id = approved.user["id"]
    approved("PUT", "/company", {**COMPANY, "description": "Texte à retirer."})
    approved("PUT", "/company/page", {"culture": "Culture à retirer.", "video_url": "https://youtu.be/dQw4w9WgXcQ"})
    send(client, company_id, kind="company")
    row = admin("GET", "/api/admin/reports")["reports"][0]
    assert "youtu.be" in row["excerpt"] and "Culture à retirer." in row["excerpt"]
    path = f"/api/admin/reports/{row['id']}"
    admin("POST", f"{path}/decision", {"outcome": "removed", "measure": "text", **REASONING})
    page = client.get(f"/companies/{company_id}").json()["company"]
    assert (page["description"], page["culture"], page["video"]) == ("", "", None)
    admin("POST", f"{path}/restore")
    back = get_company(company_id)
    assert (back["description"], back["culture"]) == ("Texte à retirer.", "Culture à retirer.")
    assert back["video_url"] == "https://youtu.be/dQw4w9WgXcQ"

    suspended = admin(
        "POST", "/api/admin/restrictions",
        {"kind": "company", "target_id": str(company_id), "measure": "suspend", **REASONING},
    )
    assert suspended["companies"][0]["status"] == "refused"
    assert client.get(f"/public-offers/{offer['id']}").status_code == 404
    assert "propres contrôles" in approved("GET", "/api/support/messages")["messages"][-1]["body"]
    admin("POST", f"/api/admin/reports/{suspended['reports'][0]['id']}/restore")
    assert client.get(f"/companies/{company_id}").status_code == 200


def test_post_of_a_company_page(client, admin, approved, mails):  # noqa: F811
    approved("POST", "/company/posts", {"kind": "job_sheet", "title": "Soudeur", "detail": "Chef", "body": "Texte."})
    page = f"/companies/{approved.user['id']}"
    post = client.get(page).json()["company"]["posts"][0]["id"]
    approved("POST", "/reports", {"kind": "post", "target_id": str(post), **REPORT}, code=400)  # its own
    send(client, post, kind="post")
    row = admin("GET", "/api/admin/reports")["reports"][0]
    assert (row["title"], row["excerpt"]) == ("Soudeur", "Chef\n\nTexte.")
    path = f"/api/admin/reports/{row['id']}"
    admin("POST", f"{path}/decision", {"outcome": "removed", "measure": "post", **REASONING})
    assert client.get(page).json()["company"]["posts"] == []
    send(client, post, 404, kind="post", email="zoe@example.com")
    admin("POST", f"{path}/restore")
    assert len(client.get(page).json()["company"]["posts"]) == 1


def test_content_already_gone_and_deleted_accounts(client, admin, approved, offer, candidate, mails):  # noqa: F811
    from auth import delete_user_account

    candidate("POST", "/reports", {"kind": "offer", "target_id": str(offer["id"]), **REPORT})
    send(client, offer["id"])
    assert delete_user_account(candidate.user["id"])[0]
    assert delete_user_account(approved.user["id"])[0]
    rows = admin("GET", "/api/admin/reports")["reports"]
    assert {(r["author_name"], r["excerpt"], r["title"]) for r in rows} == {("", "", "")}
    assert {r["reporter_email"] for r in rows} == {"paul@example.com", ""}
    mails.clear()
    admin("POST", f"/api/admin/reports/{rows[0]['id']}/decision", {"outcome": "gone"})
    assert {r["status"] for r in admin("GET", "/api/admin/reports")["reports"]} == {"gone"}
    assert "n'est plus en ligne" in " ".join(text for _, _, text in mails)


def test_decided_reports_are_deleted_after_a_year(client, admin, offer, mails):  # noqa: F811
    from services.data_retention import purge_old_data

    send(client, offer["id"])
    send(client, offer["id"], reason="hate")
    row = admin("GET", "/api/admin/reports")["reports"][0]
    admin("POST", f"/api/admin/reports/{row['id']}/decision", {"outcome": "kept", "explanation": "Rien à signaler."})
    now = datetime.now(timezone.utc)
    assert purge_old_data(now + timedelta(days=300))["reports"] == 0
    assert purge_old_data(now + timedelta(days=400))["reports"] == 1  # the open one stays


def test_texts_exist_in_every_interface_language():
    import json
    from pathlib import Path

    texts = {code: json.loads(Path(f"locales/{code}.json").read_text("utf-8")) for code in ("fr", "en", "es", "de", "it", "pt")}
    keys = [key for key in texts["fr"] if key.startswith("report.")]

    from services.reports import TARGETS

    for kind, target in TARGETS.items():
        assert {f"report.kind.{kind}", *(f"report.measure.{name}" for name in target.measures)} <= set(keys)
    for code, known in texts.items():
        assert [key for key in keys if not known.get(key)] == [], code
