"""Reference data routes used by the React interface."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _client() -> TestClient:
    from api.main import app

    return TestClient(app)


def test_form_options_lists_accepted_values():
    body = _client().get("/meta/options").json()
    assert "CDI" in body["contract_types"]
    assert {"value": "confirme", "label": body["experience_levels"][1]["label"]} in body["experience_levels"]
    assert any(item["value"] == "Informatique" for item in body["sectors"])
    assert "France" in body["countries"]


def test_france_regions_include_departments():
    regions = _client().get("/geo/fr/regions").json()
    idf = next(r for r in regions if r["name"] == "Île-de-France")
    assert {"code": "75", "name": "Paris"} in idf["departments"]


def test_communes_rejects_unknown_department():
    assert _client().get("/geo/fr/departments/999/communes").status_code == 404


def test_communes_uses_geo_api(monkeypatch):
    import api.meta as meta

    meta._communes.cache_clear()
    monkeypatch.setattr(meta, "fetch_commune_names", lambda code: ("Paris",) if code == "75" else ())
    assert _client().get("/geo/fr/departments/75/communes").json() == ["Paris"]
    meta._communes.cache_clear()
