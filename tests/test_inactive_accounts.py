"""Unused accounts: an e-mail first, then deletion after two years."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from auth import authenticate_user, get_user_by_id, register_user
from database import adapt_sql, connect
from persistence import init_persistence_tables
from services import inactive_accounts
from services.inactive_accounts import run_due_inactive_accounts

NOW = datetime(2026, 12, 29, 9, tzinfo=timezone.utc)


def _account(email: str, seen: datetime, **columns: object) -> int:
    ok, message = register_user("Jane Doe", email, "Secret123!")
    assert ok, message
    values = {"created_at": seen.isoformat(), "last_login_at": seen.isoformat(), "email_verified": 1, **columns}
    with connect() as conn:
        user_id = int(conn.execute(adapt_sql("SELECT id FROM users WHERE email = ?"), (email,)).fetchone()["id"])
        names = ", ".join(f"{name} = ?" for name in values)
        conn.execute(adapt_sql(f"UPDATE users SET {names} WHERE id = ?"), (*values.values(), user_id))
    return user_id


@pytest.fixture()
def mails(sqlite_db, monkeypatch):
    init_persistence_tables()
    sent = {"to": [], "ok": True}

    def send(email, _name, _language, kind, _path, values):
        assert kind == "inactive_account"
        sent["to"].append((email, values["date"]))
        return sent["ok"]

    monkeypatch.setattr(inactive_accounts, "send_mail", send)
    return sent


def test_warned_once_then_deleted_after_a_month(mails):
    old = _account("old@example.com", NOW - timedelta(days=720))
    recent = _account("recent@example.com", NOW - timedelta(days=600))
    assert run_due_inactive_accounts(NOW) == {"warned": 1, "deleted": 0, "failed": 0}
    assert mails["to"] == [("old@example.com", "28/01/2027")]
    assert run_due_inactive_accounts(NOW + timedelta(days=29)) == {"warned": 0, "deleted": 0, "failed": 0}
    assert get_user_by_id(old)
    assert run_due_inactive_accounts(NOW + timedelta(days=30))["deleted"] == 1
    assert get_user_by_id(old) is None and get_user_by_id(recent)


def test_an_account_already_too_old_still_gets_its_month(mails):
    old = _account("old@example.com", NOW - timedelta(days=2000), last_login_at="")
    assert run_due_inactive_accounts(NOW) == {"warned": 1, "deleted": 0, "failed": 0}
    assert get_user_by_id(old)


def test_signing_in_keeps_the_account(mails):
    old = _account("old@example.com", NOW - timedelta(days=720))
    run_due_inactive_accounts(NOW)
    assert authenticate_user("old@example.com", "Secret123!")[0]
    with connect() as conn:  # the visit of this test, seen from its own calendar
        seen = (NOW + timedelta(days=5)).isoformat()
        conn.execute(adapt_sql("UPDATE users SET last_login_at = ? WHERE id = ?"), (seen, old))
    assert run_due_inactive_accounts(NOW + timedelta(days=60)) == {"warned": 0, "deleted": 0, "failed": 0}
    # Two years later, the old warning no longer counts.
    assert run_due_inactive_accounts(NOW + timedelta(days=900)) == {"warned": 1, "deleted": 0, "failed": 0}
    assert get_user_by_id(old)


def test_nobody_is_deleted_without_an_email_that_left(mails):
    mails["ok"] = False
    old = _account("old@example.com", NOW - timedelta(days=720))
    for days in (0, 40, 400):
        assert run_due_inactive_accounts(NOW + timedelta(days=days)) == {"warned": 0, "deleted": 0, "failed": 1}
    assert get_user_by_id(old)


def test_administrators_and_blocked_accounts_stay(mails, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "boss@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "AdminPass123!")
    long_ago = NOW - timedelta(days=1000)
    _account("boss@example.com", long_ago)
    _account("blocked@example.com", long_ago, blocked_at=long_ago.isoformat())
    assert run_due_inactive_accounts(NOW) == {"warned": 0, "deleted": 0, "failed": 0}


def test_a_company_lives_through_its_colleagues_and_its_software(mails):
    long_ago = NOW - timedelta(days=1000)
    team = _account("team@example.com", long_ago)
    colleague = _account("colleague@example.com", NOW - timedelta(days=3))
    software = _account("software@example.com", long_ago)
    with connect() as conn:
        conn.execute(
            adapt_sql("INSERT INTO company_members (user_id, company_id, created_at) VALUES (?, ?, ?)"),
            (colleague, team, long_ago.isoformat()),
        )
        conn.execute(
            adapt_sql(
                "INSERT INTO company_api_keys (company_id, name, hint, key_hash, created_at, last_used_at)"
                " VALUES (?, 'ATS', 'x', 'hash', ?, ?)"
            ),
            (software, long_ago.isoformat(), NOW.isoformat()),
        )
    assert run_due_inactive_accounts(NOW) == {"warned": 0, "deleted": 0, "failed": 0}


def test_a_forgotten_company_goes_with_its_recruiters(mails):
    long_ago = NOW - timedelta(days=1000)
    team, colleague = _account("team@example.com", long_ago), _account("colleague@example.com", long_ago)
    with connect() as conn:
        conn.execute(
            adapt_sql("INSERT INTO company_members (user_id, company_id, created_at) VALUES (?, ?, ?)"),
            (colleague, team, long_ago.isoformat()),
        )
    assert run_due_inactive_accounts(NOW)["warned"] == 2
    assert run_due_inactive_accounts(NOW + timedelta(days=31)) == {"warned": 0, "deleted": 1, "failed": 0}
    assert get_user_by_id(team) is None and get_user_by_id(colleague) is None
