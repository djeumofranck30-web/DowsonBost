"""Private notes of a company on an application, and the copy the candidate can ask for."""

from __future__ import annotations

import pytest

from database import connect
from services import application_notes
from tests.test_company_api import (  # noqa: F401 - fixtures
    COMPANY,
    OFFER,
    Session,
    admin,
    approved,
    candidate,
    client,
    company,
)


@pytest.fixture()
def application(approved, candidate):  # noqa: F811
    offer = approved("POST", "/company/offers", OFFER)["id"]
    candidate("POST", f"/company-offers/{offer}/apply")
    path = f"/company/offers/{offer}/applications"
    [received] = approved("GET", path)["applications"]
    assert received["notes"] == []
    return {"list": path, "id": received["id"], "notes": f"/company/applications/{received['id']}/notes"}


def notes(session, application):
    return session("GET", application["list"])["applications"][0]["notes"]


def stored() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) AS n FROM company_application_notes").fetchone()["n"]


def test_write_change_and_delete(approved, application):  # noqa: F811
    approved("POST", application["notes"], {"body": "  À rappeler lundi.\x00 "})
    approved("POST", application["notes"], {"body": "Bon échange."})
    first, second = notes(approved, application)
    assert (first["body"], first["author"], first["mine"]) == ("À rappeler lundi.", "Rita Holm", True)

    approved("PUT", f"/company/notes/{first['id']}", {"body": "Rappelée."})
    approved("DELETE", f"/company/notes/{second['id']}")
    assert [note["body"] for note in notes(approved, application)] == ["Rappelée."]
    approved("DELETE", f"/company/notes/{second['id']}", code=404)


def test_refused_notes(approved, application, monkeypatch):  # noqa: F811
    approved("POST", application["notes"], {"body": " \n "}, code=400)
    approved("POST", application["notes"], {"body": "x" * (application_notes.MAX_NOTE + 1)}, code=422)
    monkeypatch.setattr(application_notes, "MAX_NOTES_PER_APPLICATION", 1)
    approved("POST", application["notes"], {"body": "Une"})
    approved("POST", application["notes"], {"body": "Deux"}, code=400)
    assert stored() == 1


def test_only_the_company_and_the_author(client, admin, approved, candidate, application):  # noqa: F811
    approved("POST", application["notes"], {"body": "Privé"})
    [note] = notes(approved, application)
    client.post("/auth/register-company", json={**COMPANY, "email": "rh@rival.fr", "name": "Rival"})
    rival = Session(client, "rh@rival.fr")
    admin("POST", f"/api/admin/companies/{rival.user['id']}/status", {"status": "approved"})
    rival("POST", application["notes"], {"body": "Non"}, code=404)
    for session, code in ((rival, 404), (candidate, 403)):
        session("PUT", f"/company/notes/{note['id']}", {"body": "Non"}, code=code)
        session("DELETE", f"/company/notes/{note['id']}", code=code)

    # Another recruiter of the same company reads the note but cannot change it.
    colleague = rival.user["id"]
    [seen] = application_notes.attach_notes(approved.user["id"], colleague, [{"id": application["id"]}])
    assert (seen["notes"][0]["body"], seen["notes"][0]["mine"]) == ("Privé", False)
    with pytest.raises(application_notes.CompanyError):
        application_notes.delete_note(approved.user["id"], colleague, note["id"])


def test_the_candidate_gets_them_only_in_the_copy_of_their_data(approved, candidate, application):  # noqa: F811
    approved("POST", application["notes"], {"body": "Très bon profil"})
    for path in ("/company-applications", "/company-offers"):
        assert "Très bon profil" not in str(candidate("GET", path))

    [exported] = candidate("GET", "/users/me/export")["company_applications"]
    [note] = exported["company_notes"]
    assert note["body"] == "Très bon profil" and "Rita" not in str(note)
    [own] = approved("GET", "/users/me/export")["company_application_notes"]
    assert (own["body"], own["author"]) == ("Très bon profil", "Rita Holm")


@pytest.mark.parametrize("end", ["withdrawn", "candidate", "company", "expired"])
def test_notes_go_away_with_the_application(approved, candidate, application, end):  # noqa: F811
    from services.data_retention import purge_old_data

    approved("POST", application["notes"], {"body": "Privé"})
    if end == "withdrawn":
        candidate("DELETE", f"/company-applications/{application['id']}")
    elif end == "expired":
        with connect() as conn:
            conn.execute("UPDATE company_applications SET created_at = '2020-01-01', updated_at = '2020-01-01'")
        purge_old_data()
    else:
        (approved if end == "company" else candidate)("DELETE", "/users/me")
    assert stored() == 0
