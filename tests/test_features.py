"""Parts of the site closed and opened again by the administrators."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from services import features
from tests.test_admin_journal import _enter, _lines, _member, client  # noqa: F401


def _close(client, admin, key, **body):  # noqa: F811
    return client.put(f"/api/admin/features/{key}", json={"open": False, **body}, headers=admin)


def test_a_closed_part_answers_politely_then_comes_back(client):  # noqa: F811
    owner = _enter(client)
    assert client.get("/meta/features").json() == {"closed": []}
    assert client.get("/events").status_code == 401
    assert _close(client, owner, "events", message="Retour lundi matin.").status_code == 200
    closed = client.get("/events")
    assert (closed.status_code, closed.json()["detail"]) == (503, "Retour lundi matin.")
    assert client.get("/meta/features").json()["closed"][0]["pages"] == ["/rencontres"]
    assert client.get("/me/salaries").status_code == 401  # the rest of the site goes on
    client.put("/api/admin/features/events", json={"open": True}, headers=owner)
    assert client.get("/events").status_code == 401
    assert [(one["target"], one["detail"]) for one in _lines(client, owner)[:2]] == [
        ("Forums et rencontres", "Rallumée"), ("Forums et rencontres", "Coupée jusqu’à nouvel ordre"),
    ]


def test_it_opens_again_by_itself(client, monkeypatch):  # noqa: F811
    _close(client, _enter(client), "sign_up", hours=2)
    assert client.post("/auth/register", json={}).status_code == 503
    assert client.post("/auth/register-company", json={}).status_code == 422
    later = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    monkeypatch.setattr(features, "now_iso", lambda: later)
    assert client.post("/auth/register", json={}).status_code == 422


def test_who_can_change_them(client):  # noqa: F811
    owner = _enter(client)
    assert _close(client, _member(client, owner, "manager"), "video").status_code == 200
    assert _close(client, _member(client, owner, "support", "s@example.com"), "video").status_code == 403
    assert _close(client, owner, "unknown").status_code == 404
    assert _close(client, owner, "video", hours=10_000).status_code == 400


def test_the_administration_and_the_sign_in_never_close(client):  # noqa: F811
    owner = _enter(client)
    for key in features.FEATURES:
        _close(client, owner, key)
    assert client.get("/api/admin/features", headers=owner).status_code == 200
    assert client.post("/auth/login", json={}).status_code == 422
    assert client.get("/api/support/conversations").status_code == 401


def test_every_address_exists():
    """A route that changes its address must not become impossible to close."""
    from api.main import app

    paths = [(method.upper(), re.sub(r"\{\w+\}", "1", path)) for path, item in app.openapi()["paths"].items() for method in item]
    for feature in features.FEATURES.values():
        for wanted, pattern in feature.addresses:
            assert any(re.match(pattern, path) and wanted in ("", method) for method, path in paths), pattern


def test_every_page_exists():
    from pathlib import Path

    routes = Path("frontend/src/App.tsx").read_text(encoding="utf-8")
    for feature in features.FEATURES.values():
        for page in feature.pages:
            assert f'path="{page.strip("/$")}' in routes or f'path="{page.rstrip("$/")}' in routes, page


def test_the_scheduled_searches_wait(client, monkeypatch, capsys):  # noqa: F811
    from scripts import run_scheduled_search

    _close(client, _enter(client), "analysis")
    monkeypatch.setattr("persistence.get_users_due_for_auto_search", lambda: 1 / 0)
    assert run_scheduled_search.main() == 0
    assert "closed" in capsys.readouterr().out


def test_kinds_of_analysis_close_one_by_one(client):  # noqa: F811
    owner = _enter(client)

    def offered():
        options = client.get("/meta/analysis").json()
        return [one["value"] for one in options["depths"]], options["default_depth"]

    assert offered() == (["rapide", "standard", "etendu"], "standard")
    assert _close(client, owner, "analysis_standard").status_code == 200
    assert offered() == (["rapide", "etendu"], "rapide")
    # The closest cheaper one, or the cheapest one left.
    assert [features.open_depth(one) for one in ("rapide", "standard", "etendu", "complet")] == [
        "rapide", "rapide", "etendu", "etendu",
    ]
    assert _close(client, owner, "analysis_rapide").status_code == 200
    assert offered() == (["etendu"], "etendu")
    assert features.open_depth("rapide") == "etendu"
    assert _close(client, owner, "analysis_etendu").status_code == 400
    client.put("/api/admin/features/analysis_standard", json={"open": True}, headers=owner)
    assert offered() == (["standard", "etendu"], "standard")


def test_a_closed_kind_of_analysis_is_replaced_in_the_queue(client):  # noqa: F811
    from auth import authenticate_user, register_user
    from services.analysis_queue import enqueue_analysis_job, get_analysis_job

    _close(client, _enter(client), "analysis_standard")
    assert register_user(
        "Jane Doe", "jane@example.com", "Secret123!", target_job_title="Developer", contract_type="CDI",
        experience_level="confirme", selected_countries=["France"], admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}], selected_cities=["Paris"],
    )[0]
    user = authenticate_user("jane@example.com", "Secret123!")[2]
    job_id, error = enqueue_analysis_job(
        int(user["id"]), {}, job_provider="all", analysis_depth="standard", cv_fingerprint="f", cv_text="CV", trigger_source="auto",
    )
    assert not error
    job = get_analysis_job(job_id, int(user["id"]))
    assert (job["analysis_depth"], job["matching_pool"]) == ("rapide", 15)


def test_the_administrator_chooses_the_number_of_offers(client):  # noqa: F811
    from services import analysis_sizes

    owner = _enter(client)
    shown = client.get("/api/admin/features", headers=owner).json()["analyses"]
    assert shown["sizes"] == {"rapide": 15, "standard": 30, "etendu": 60}
    assert 0 < shown["per_offer"] < shown["fixed"]

    def choose(rapide, standard, etendu, who=owner):
        wanted = {"rapide": rapide, "standard": standard, "etendu": etendu}
        return client.put("/api/admin/analysis-sizes", json=wanted, headers=who).status_code

    assert choose(10, 20, 40) == 200
    options = client.get("/meta/analysis").json()["depths"]
    assert [(one["offers"], str(one["offers"]) in one["label"]) for one in options] == [(10, True), (20, True), (40, True)]
    assert _lines(client, owner)[0]["detail"] == "Rapide 10, normale 20, étendue 40"
    assert choose(10, 20, 400) == 400
    assert choose(30, 20, 40) == 400
    assert choose(10, 20, 30, _member(client, owner, "support", "s@example.com")) == 403
    assert analysis_sizes.sizes() == {"rapide": 10, "standard": 20, "etendu": 40}
