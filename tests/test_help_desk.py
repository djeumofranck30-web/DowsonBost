"""Requests sent to the team: from the first message to « C'est réglé »."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from services import help_desk
from services.data_retention import purge_old_data
from tests.test_admin_journal import _candidate, _enter, _member, client  # noqa: F401


@pytest.fixture()
def jane(client):  # noqa: F811
    _candidate()
    token = client.post("/auth/login", json={"email": "jane@example.com", "password": "Secret123!"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _ask(client, jane, subject="CV illisible", category="cv"):  # noqa: F811
    answer = client.post("/api/support/requests", json={"subject": subject, "category": category, "body": "Aidez-moi"}, headers=jane)
    assert answer.status_code == 200, answer.text
    return answer.json()["conversation"]


def _mine(client, jane):  # noqa: F811
    return client.get("/api/support/conversations", headers=jane).json()["conversations"]


def _inbox(client, admin, **filters):  # noqa: F811
    return client.get("/api/admin/support/conversations", headers=admin, params=filters).json()


def test_a_request_moves_by_itself(client, jane):  # noqa: F811
    owner = _enter(client)
    number = _ask(client, jane)["id"]
    assert (_mine(client, jane)[0]["status"], _mine(client, jane)[0]["subject"]) == ("open", "CV illisible")
    assert [one["id"] for one in _inbox(client, owner, state="todo")["conversations"]] == [number]

    client.post(f"/api/admin/support/threads/{number}", json={"body": "Voici comment faire"}, headers=owner)
    request = _mine(client, jane)[0]
    assert (request["status"], request["assigned_to"], bool(request["first_reply_at"])) == ("answered", "boss@example.com", True)
    assert _inbox(client, owner, state="todo")["conversations"] == []

    client.post("/api/support/messages", json={"body": "Et ensuite ?", "conversation_id": number}, headers=jane)
    assert _mine(client, jane)[0]["status"] == "progress"  # someone already deals with it

    closed = client.post(f"/api/support/requests/{number}/solved", json={"solved": True}, headers=jane)
    assert closed.json()["conversation"]["status"] == "resolved"
    figures = _inbox(client, owner)["figures"]
    assert (figures["helpful_percent"], figures["received"], figures["to_do"]) == (100, 1, 0)
    client.post(f"/api/support/requests/{number}/solved", json={"solved": False}, headers=jane)
    assert _mine(client, jane)[0]["status"] == "progress"


def test_the_team_follows_a_request(client, jane):  # noqa: F811
    owner = _enter(client)
    helper = _member(client, owner, "support")
    reader = _member(client, owner, "reading", "reader@example.com")
    first, second = _ask(client, jane)["id"], _ask(client, jane, "Bug", "bug")["id"]
    path = f"/api/admin/support/threads/{second}"
    changes = {"urgent": True, "assigned_to": "helper@example.com"}
    assert client.patch(path, json=changes, headers=helper).json()["request"]["status"] == "progress"
    assert [one["id"] for one in _inbox(client, owner, state="todo")["conversations"]] == [second, first]
    assert [one["id"] for one in _inbox(client, helper, mine=True)["conversations"]] == [second]
    assert client.patch(path, json={"assigned_to": "reader@example.com"}, headers=helper).status_code == 400
    assert client.patch(path, json={"status": "lost"}, headers=helper).status_code == 400
    assert client.patch(path, json=changes, headers=reader).status_code == 403


def test_the_notes_stay_inside_the_team(client, jane):  # noqa: F811
    owner = _enter(client)
    number = _ask(client, jane)["id"]
    path = f"/api/admin/support/threads/{number}"
    client.post(f"{path}/notes", json={"body": "Déjà appelée hier"}, headers=owner)
    assert client.get(path, headers=owner).json()["notes"][0]["body"] == "Déjà appelée hier"
    seen = client.get("/api/support/messages", params={"conversation_id": number}, headers=jane).text
    assert "hier" not in seen + str(_mine(client, jane))
    assert client.post(f"{path}/notes", json={"body": " "}, headers=owner).status_code == 400


def test_nobody_closes_the_request_of_someone_else(client, jane):  # noqa: F811
    _candidate("ali@example.com", "Ali Martin")
    token = client.post("/auth/login", json={"email": "ali@example.com", "password": "Secret123!"}).json()["access_token"]
    path = f"/api/support/requests/{_ask(client, jane)['id']}/solved"
    assert client.post(path, json={"solved": True}, headers={"Authorization": f"Bearer {token}"}).status_code == 404


def test_limits(client, jane):  # noqa: F811
    assert client.post("/api/support/requests", json={"category": "?", "body": "x"}, headers=jane).status_code == 400
    assert client.post("/api/support/requests", json={"body": "  "}, headers=jane).status_code == 400
    for _ in range(10):
        _ask(client, jane)
    assert client.post("/api/support/requests", json={"body": "encore"}, headers=jane).status_code == 400


def test_an_old_answer_closes_the_request(client, jane):  # noqa: F811
    owner = _enter(client)
    answered, waiting = _ask(client, jane)["id"], _ask(client, jane)["id"]
    client.post(f"/api/admin/support/threads/{answered}", json={"body": "Voilà"}, headers=owner)
    purge_old_data(datetime.now(timezone.utc) + timedelta(days=11))
    assert {one["id"]: one["status"] for one in _mine(client, jane)} == {answered: "resolved", waiting: "open"}


def test_conversations_from_before_get_a_state(sqlite_db):
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE support_conversations (id INTEGER PRIMARY KEY, user_id INTEGER, created_at TEXT, created_by TEXT)")
        conn.execute("CREATE TABLE support_messages (id INTEGER PRIMARY KEY, conversation_id INTEGER, sender_role TEXT)")
        for number, senders in enumerate((["user"], ["user", "admin"], []), start=1):
            conn.execute("INSERT INTO support_conversations VALUES (?, 1, '', 'user')", (number,))
            for sender in senders:
                conn.execute("INSERT INTO support_messages (conversation_id, sender_role) VALUES (?, ?)", (number, sender))
        help_desk.ensure_help_desk_tables(conn)
        help_desk.ensure_help_desk_tables(conn)
        rows = conn.execute("SELECT status FROM support_conversations ORDER BY id").fetchall()
    assert [row["status"] for row in rows] == ["open", "answered", "answered"]
