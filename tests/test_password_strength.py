"""New passwords: eight characters of three kinds, and not one everybody tries."""

from __future__ import annotations

import pytest

from auth import _validate_password


@pytest.mark.parametrize("password", ["Exemple2026", "exemple-2026", "Tr0is-Mots", "Éléphant7", "aB3aB3aB"])
def test_accepted(password):
    assert _validate_password(password) == (True, "")


@pytest.mark.parametrize("password", ["12345678", "password", "exemple2026", "EXEMPLE!", "aB3!", "  aB3!   "])
def test_too_simple(password):
    ok, message = _validate_password(password)
    assert not ok and "3 sortes" in message


@pytest.mark.parametrize("password", ["Password1", "P@ssw0rd2026!", "Motdepasse1!", "Azerty123", "DowsonBost2026"])
def test_too_common(password):
    ok, message = _validate_password(password)
    assert not ok and "trop courant" in message


def test_an_older_simple_password_still_opens_its_account(sqlite_db):
    from auth import _hash_password, authenticate_user, register_user
    from database import adapt_sql, connect

    assert register_user("Jane Doe", "jane@example.com", "Secret123!")[0]
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE users SET password_hash = ?, email_verified = 1"), (_hash_password("12345678"),))
    assert authenticate_user("jane@example.com", "12345678")[0]
