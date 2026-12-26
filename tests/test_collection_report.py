"""What the administrators see of the collection of offers, and when they are told."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

import job_providers
from database import connect
from services import offer_collection
from services.admin_events import list_admin_events, record_board_down
from services.incident_alerts import run_due_incident_alerts
from services.offer_collection import collection_report, run_due_offer_collection
from services.offer_store import register_search
from tests.test_company_api import admin, client  # noqa: F401 — fixtures
from tests.test_offer_store import KEYS, board_offer


@pytest.fixture
def boards(sqlite_db, monkeypatch):
    """Two companies; what each one shows can be changed."""
    from persistence import init_persistence_tables

    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    init_persistence_tables()
    shown = {"acme": [board_offer("1"), board_offer("2", _country="be")], "globex": []}
    monkeypatch.setattr(
        offer_collection,
        "whole_boards",
        lambda: [(f"lever:{name}", name.title(), lambda name=name: shown[name]) for name in shown],
    )
    return shown


def ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).replace(microsecond=0).isoformat()


def test_report_shows_countries_and_the_failing_sites_first(boards) -> None:
    assert collection_report()["stopped"] is True  # never ran
    run_due_offer_collection()
    report = collection_report()
    assert (report["offers"], report["stopped"]) == (2, False)
    assert {item["name"]: item["offers"] for item in report["countries"]} == {"France": 1, "Belgique": 1}
    failing, working = report["boards"]
    assert (failing["company"], failing["error"], failing["succeeded_at"]) == ("Globex", "Aucune offre sur ce site.", "")
    assert (working["company"], working["offers"], working["error"]) == ("Acme", 2, "")
    assert report["france_travail"]["configured"] is False

    since = failing["failing_since"]
    boards["globex"] = [board_offer("3")]
    run_due_offer_collection()
    assert since and not any(board["error"] or board["failing_since"] for board in collection_report()["boards"])


def test_the_reason_of_a_failure_is_kept(boards, monkeypatch) -> None:
    monkeypatch.setattr(job_providers.requests, "get", lambda *_a, **_k: MagicMock(ok=False, status_code=503))
    monkeypatch.setattr(
        offer_collection, "whole_boards",
        lambda: [("lever:acme", "Acme", lambda: job_providers._fetch_lever_board("acme", "Acme"))],
    )
    run_due_offer_collection()
    assert "erreur 503" in collection_report()["boards"][0]["error"]


def test_france_travail_stopped_is_told_once_a_day_after_an_hour(boards, monkeypatch) -> None:
    monkeypatch.setattr(offer_collection, "get_secret", lambda key, default="": KEYS.get(key, default))
    monkeypatch.setattr(
        offer_collection, "collect_offers", MagicMock(side_effect=RuntimeError("France Travail refuse les clés"))
    )
    register_search("france_travail:comptable", "comptable")

    def stopped() -> list[dict]:
        return [event for event in list_admin_events() if event["kind"] == "collect.failed"]

    run_due_offer_collection()
    assert stopped() == []  # a short cut
    with connect() as conn:
        conn.execute("UPDATE offer_collections SET failing_since = ? WHERE name = 'france_travail'", (ago(2),))
    for _ in range(3):
        run_due_offer_collection()
    (event,) = stopped()
    assert "refuse les clés" in event["message"]

    sent = []
    monkeypatch.setenv("ADMIN_EMAIL", "boss@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "AdminPass123!")
    monkeypatch.setattr("services.incident_alerts.email_configured", lambda: True)
    monkeypatch.setattr(
        "services.incident_alerts.send_alert_email", lambda _to, subject, *_a, **_k: sent.append(subject) or (True, "")
    )
    assert run_due_incident_alerts() == "sent"
    assert sent == ["[DowsonBost] La collecte des offres est arrêtée"]

    monkeypatch.setattr(offer_collection, "collect_offers", lambda *_a: ([board_offer("ft")], True))
    run_due_offer_collection()
    source = collection_report()["france_travail"]
    assert (source["offers"], source["searches"], source["error"], source["failing_since"]) == (1, 1, "", "")


def test_a_missing_site_is_told_once_a_day(sqlite_db) -> None:
    def told() -> int:
        return sum(event["kind"] == "search.board_down" for event in list_admin_events())

    for _ in range(3):  # a new process each time, and the administrator has read the first one
        record_board_down(company="Acme", address="https://x.test", status=404)
        with connect() as conn:
            conn.execute("UPDATE admin_events SET read_at = 'x', created_at = ?", (ago(2),))
    record_board_down(company="Globex", address="https://x.test", status=404)
    assert told() == 2
    with connect() as conn:
        conn.execute("UPDATE admin_events SET created_at = ?", (ago(25),))
    record_board_down(company="Acme", address="https://x.test", status=404)
    assert told() == 3


def test_only_administrators_read_it(client, admin) -> None:  # noqa: F811
    assert client.get("/api/admin/collection").status_code == 401
    assert "boards" in admin("GET", "/api/admin/collection")
