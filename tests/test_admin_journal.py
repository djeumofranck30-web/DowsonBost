"""Every change made in the administration space leaves a line, readable by the owner only."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.main import app
from auth import register_user
from services import admin_journal, admin_team

OWNER, PASSWORD = "boss@example.com", "AdminPass123!"


@pytest.fixture()
def client(sqlite_db, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", OWNER)
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    return TestClient(app)


def _enter(client, email=OWNER, password=PASSWORD):
    answer = client.post("/api/admin/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {answer.json()['access_token']}"}


def _member(client, owner, role, email="helper@example.com"):
    link = client.post("/api/admin/team", json={"email": email, "role": role}, headers=owner).json()["link"]
    admin_team.accept(link.split("invitation=")[1], "Secret123!")
    return _enter(client, email, "Secret123!")


def _candidate(email="jane@example.com", name="Jane Doe"):
    ok, message = register_user(
        name, email, "Secret123!", target_job_title="Dev", contract_type="CDI", experience_level="confirme",
        selected_countries=["France"], admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}], selected_cities=["Paris"],
    )
    assert ok, message
    from auth import authenticate_user

    return int(authenticate_user(email, "Secret123!")[2]["id"])


def _lines(client, headers, **filters):
    return client.get("/api/admin/journal", headers=headers, params=filters).json()["lines"]


def test_every_route_that_changes_something_has_its_line():
    def paths(router, prefix=""):
        for route in router.routes:
            if hasattr(route, "methods"):
                yield prefix + route.path, route.methods

    from api import admin, admin_tools, ai_services, follow_up, service_keys, site_reviews, two_factor

    changes = {
        (method, path.removeprefix("/api/admin"))
        for module in (admin, admin_tools, ai_services, follow_up, service_keys, site_reviews, two_factor)
        for path, methods in paths(module.router)
        for method in methods
        if path.startswith("/api/admin") and method not in ("GET", "HEAD")
    }
    without_session = {("POST", "/login"), ("POST", "/invitation")}
    assert changes - without_session == set(admin_journal.ACTIONS) | admin_journal.SILENT


def test_a_change_is_written_with_its_author_and_its_target(client):
    owner = _enter(client)
    helper = _member(client, owner, "support")
    jane = _candidate()
    assert client.post(f"/api/admin/support/conversations/{jane}", json={"body": "Bonjour"}, headers=helper).status_code == 200
    line = _lines(client, owner)[0]
    assert (line["label"], line["admin_email"], line["admin_role"]) == ("Réponse envoyée", "helper@example.com", "support")
    assert line["target"] == "Jane Doe (jane@example.com)"
    assert [one["action"] for one in _lines(client, owner, group="team")] == ["sign_in", "team.invite", "sign_in"]


def test_reading_and_failures_leave_nothing_but_refusals_do(client):
    owner = _enter(client)
    helper = _member(client, owner, "support")
    before = len(_lines(client, owner))
    assert client.get("/api/admin/overview", headers=helper).status_code == 200
    assert client.delete("/api/admin/users/999", headers=owner).status_code == 400
    assert len(_lines(client, owner)) == before
    assert client.delete("/api/admin/users/999", headers=helper).status_code == 403
    client.post("/api/admin/login", json={"email": OWNER, "password": "wrong"})
    assert [one["action"] for one in _lines(client, owner)[:2]] == ["sign_in.refused", "refused"]
    assert _lines(client, owner)[1]["detail"] == "essai : Compte supprimé"


def test_a_deleted_account_leaves_no_name(client):
    owner = _enter(client)
    jane = _candidate()
    client.post(f"/api/admin/support/conversations/{jane}", json={"body": "Bonjour"}, headers=owner)
    assert client.delete(f"/api/admin/users/{jane}", headers=owner).status_code == 200
    lines = _lines(client, owner)
    assert lines[0]["label"] == "Compte supprimé" and lines[0]["sensitive"]
    assert "jane" not in str(lines).lower()


def test_only_the_owner_reads_it(client):
    owner = _enter(client)
    for number, role in enumerate(admin_team.ROLES):
        member = _member(client, owner, role, f"{number}@example.com")
        assert client.get("/api/admin/journal", headers=member).status_code == 403
        assert client.get("/api/admin/journal/csv", headers=member).status_code == 403


def test_search_filters_pages_and_export(client):
    owner = _enter(client)
    for number in range(60):
        admin_journal.record("costs.save", email=OWNER, role="owner", detail=f"essai {number}")
    admin_journal.record("offer.accept", email="x@example.com", target="=cmd()")
    page = client.get("/api/admin/journal", headers=owner).json()
    assert len(page["lines"]) == 50 and page["more"] and page["total"] == 62
    rest = client.get("/api/admin/journal", headers=owner, params={"before": page["lines"][-1]["id"]}).json()
    assert len(rest["lines"]) == 12 and not rest["more"]
    assert len(_lines(client, owner, q="vérifiée")) == 1
    assert len(_lines(client, owner, q="essai 59")) == 1
    assert len(_lines(client, owner, email="x@example.com", days=1)) == 1
    assert _lines(client, owner, sensitive=True) == []
    export = client.get("/api/admin/journal/csv", headers=owner, params={"group": "contents"})
    assert "'=cmd()" in export.text and export.text.count("\r\n") == 2


def test_old_lines_go_away(client):
    from datetime import datetime, timedelta, timezone

    from services.data_retention import purge_old_data

    admin_journal.record("sign_in", email=OWNER)
    assert purge_old_data(datetime.now(timezone.utc) + timedelta(days=300))["journal"] == 0
    assert purge_old_data(datetime.now(timezone.utc) + timedelta(days=400))["journal"] == 1
