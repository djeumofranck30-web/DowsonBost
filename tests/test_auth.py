"""Auth backend tests."""

from __future__ import annotations


from auth import (
    authenticate_user,
    create_password_reset_token,
    get_user_by_id,
    join_full_name,
    preserve_person_name,
    register_user,
    reset_password_with_token,
    split_full_name,
)


def _register_kwargs(**overrides):
    data = {
        "target_job_title": "Developer",
        "contract_type": "CDI",
        "experience_level": "confirme",
        "selected_countries": ["France"],
        "admin_regions": ["Île-de-France"],
        "selected_departments": [{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        "selected_cities": ["Paris"],
    }
    data.update(overrides)
    return data


def test_register_and_login(sqlite_db):
    ok, msg = register_user(
        "Jane Doe",
        "jane@example.com",
        "Secret123!",
        **_register_kwargs(),
    )
    assert ok, msg

    ok_login, _, logged_in = authenticate_user("jane@example.com", "Secret123!")
    assert ok_login
    assert logged_in["email"] == "jane@example.com"


def test_password_reset_token_flow(sqlite_db):
    ok, msg = register_user(
        "John Doe",
        "john@example.com",
        "Secret123!",
        **_register_kwargs(target_job_title="Analyst"),
    )
    assert ok, msg
    ok, _, token = create_password_reset_token("john@example.com")
    assert ok
    assert token

    ok_reset, msg = reset_password_with_token(token, "NewSecret456!")
    assert ok_reset, msg

    ok_old, _, _ = authenticate_user("john@example.com", "Secret123!")
    assert not ok_old

    ok_new, _, _ = authenticate_user("john@example.com", "NewSecret456!")
    assert ok_new


def test_preserve_person_name_keeps_user_capitals():
    assert preserve_person_name("  jean-PIERRE   de GAULLE ") == "jean-PIERRE de GAULLE"
    assert preserve_person_name("McDonald") == "McDonald"
    assert join_full_name("jean-PIERRE", "de GAULLE") == "jean-PIERRE de GAULLE"
    first, last = split_full_name("jean-PIERRE de GAULLE")
    assert first == "jean-PIERRE"
    assert last == "de GAULLE"


def test_register_stores_name_exactly_as_typed(sqlite_db):
    ok, msg = register_user(
        "jean-PIERRE de GAULLE",
        "pierre.case@example.com",
        "Secret123!",
        **_register_kwargs(),
    )
    assert ok, msg
    ok_login, _, user = authenticate_user("pierre.case@example.com", "Secret123!")
    assert ok_login
    assert user["full_name"] == "jean-PIERRE de GAULLE"
    stored = get_user_by_id(int(user["id"]))
    assert stored["full_name"] == "jean-PIERRE de GAULLE"
