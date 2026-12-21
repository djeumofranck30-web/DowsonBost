"""Saved profile values must survive until the user changes them."""

from __future__ import annotations

from auth import get_user_by_id, register_user, update_user_profile

def test_update_user_profile_roundtrip_until_next_change(sqlite_db) -> None:
    ok, msg = register_user(
        "Jane Doe",
        "jane.persist@example.com",
        "Secret123!",
        target_job_title="Developer",
        contract_type="CDI",
        experience_level="confirme",
        selected_countries=["Canada"],
        geo_by_country={
            "Canada": {
                "level1": ["Ontario"],
                "level2": [],
                "cities": ["Toronto"],
                "all_cities": False,
            }
        },
        phone="0600000000",
        job_max_age_days=14,
    )
    assert ok, msg
    from auth import authenticate_user

    logged_ok, _, user = authenticate_user("jane.persist@example.com", "Secret123!")
    assert logged_ok and user is not None
    user_id = int(user["id"])
    assert user["target_job_title"] == "Developer"
    assert user["selected_countries"] == ["Canada"]

    ok, message, updated = update_user_profile(
        user_id,
        "Jane Doe",
        "",
        "",
        [],
        [],
        [],
        False,
        "Canada",
        "CDI",
        "departement",
        20,
        "confirme",
        ["Informatique"],
        "Ingénieure Python",
        30,
        selected_countries=["Canada"],
        geo_by_country={
            "Canada": {
                "level1": ["Quebec"],
                "level2": [],
                "cities": ["Montréal"],
                "all_cities": False,
            }
        },
        phone="0611223344",
        work_mode="hybrid",
        salary_min=60000,
        skills_text="Python, FastAPI",
        diplomas_text=user.get("diplomas_text") or "",
        experiences_text=user.get("experiences_text") or "",
        daily_rate=0,
        portfolio_url="",
    )
    assert ok, message
    stored = get_user_by_id(user_id)
    assert stored is not None
    assert stored["target_job_title"] == "Ingénieure Python"
    assert stored["selected_countries"] == ["Canada"]
    assert stored["phone"] == "0611223344"
    assert stored["work_mode"] == "hybrid"
    assert stored["salary_min"] == 60000
    assert "FastAPI" in stored["skills_text"]
    assert stored["job_max_age_days"] == 30
    canada = (stored.get("geo_by_country") or {}).get("Canada") or {}
    assert "Quebec" in (canada.get("level1") or [])
    assert "Montréal" in (canada.get("cities") or [])

    again = get_user_by_id(user_id)
    assert again["target_job_title"] == stored["target_job_title"]
    assert again["selected_countries"] == stored["selected_countries"]
    assert again["geo_by_country"] == stored["geo_by_country"]
