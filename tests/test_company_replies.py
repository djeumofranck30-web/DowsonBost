"""Messages a company keeps to write faster to candidates."""

from __future__ import annotations

from services import company_replies
from tests.test_company_api import admin, approved, candidate, client, company  # noqa: F401 - fixtures


def test_a_company_keeps_its_replies(approved, candidate, monkeypatch):  # noqa: F811
    [reply] = approved("POST", "/company/replies", {"name": " Visite  atelier ", "body": "Bonjour {prenom}, venez."})["replies"]
    assert (reply["name"], reply["body"]) == ("Visite atelier", "Bonjour {prenom}, venez.")
    approved("POST", "/company/replies", {"name": " ", "body": "Texte"}, code=400)
    monkeypatch.setattr(company_replies, "MAX_REPLIES", 1)
    approved("POST", "/company/replies", {"name": "Deux", "body": "Texte"}, code=400)
    candidate("GET", "/company/replies", code=403)
    assert approved("GET", "/users/me/export")["company_replies"][0]["name"] == "Visite atelier"

    company_replies.delete_reply(approved.user["id"] + 1, reply["id"])  # another company changes nothing
    assert approved("GET", "/company/replies")["replies"] == [reply]
    assert approved("DELETE", f"/company/replies/{reply['id']}")["replies"] == []
