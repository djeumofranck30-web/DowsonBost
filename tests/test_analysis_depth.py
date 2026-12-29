"""Analysis depth volumes: rapide 15, standard 30, etendu 60."""

from __future__ import annotations

import json
from pathlib import Path

from constants import ANALYSIS_DEPTH_OPTIONS, ANALYSIS_DEPTH_POOL
from i18n import _load_locale_file, analysis_depth_label
from persistence import init_persistence_tables
from services.analysis_queue import enqueue_analysis_job, get_analysis_job

ROOT = Path(__file__).resolve().parents[1]


def test_depth_volumes_are_15_30_60() -> None:
    assert ANALYSIS_DEPTH_OPTIONS == ("rapide", "standard", "etendu")
    assert ANALYSIS_DEPTH_POOL == {"rapide": 15, "standard": 30, "etendu": 60}


def test_depth_labels_show_offer_counts() -> None:
    _load_locale_file.cache_clear()
    fr = json.loads((ROOT / "locales/fr.json").read_text(encoding="utf-8"))
    assert "{offers}" in fr["depth.rapide"]
    assert "{offers}" in fr["depth.standard"]
    assert "{offers}" in fr["depth.etendu"]
    en = json.loads((ROOT / "locales/en.json").read_text(encoding="utf-8"))
    assert "{offers}" in en["depth.rapide"]
    assert "{offers}" in en["depth.standard"]
    assert "{offers}" in en["depth.etendu"]
    _load_locale_file.cache_clear()
    assert "15" in analysis_depth_label("rapide", 15)
    assert "30" in analysis_depth_label("standard", 30)
    assert "60" in analysis_depth_label("etendu", 60)


def test_enqueue_replaces_a_depth_no_longer_offered(sqlite_db) -> None:
    from auth import authenticate_user, register_user

    init_persistence_tables()
    ok, msg = register_user(
        "Jane Doe",
        "jane@example.com",
        "Secret123!",
        target_job_title="Developer",
        contract_type="CDI",
        experience_level="confirme",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, msg
    ok_login, _, user = authenticate_user("jane@example.com", "Secret123!")
    assert ok_login and user is not None
    profile = {
        "id": int(user["id"]),
        "full_name": "Jane Doe",
        "email": "jane@example.com",
        "target_job_title": "Developer",
        "contract_type": "CDI",
        "country": "France",
    }
    job_id, err = enqueue_analysis_job(
        int(user["id"]),
        profile,
        job_provider="adzuna",
        analysis_depth="complet",
        cv_fingerprint="fp",
        cv_text="CV texte de Jane " * 10,
    )
    assert err == ""
    stored = get_analysis_job(job_id, int(user["id"]))
    assert stored is not None
    assert stored["analysis_depth"] == "etendu"
    assert int(stored["matching_pool"]) == 60
    assert int(stored["matching_top"]) == 60


def test_matching_keeps_only_requested_best_subset() -> None:
    source = (ROOT / "services/pipeline.py").read_text(encoding="utf-8")
    start = source.index("def build_matching_results(")
    body = source[start:]
    assert "return results[: max(0, int(top_n))], partial_matches" in body
    assert "def cap_results_to_requested_best(" in body


def test_display_limit_follows_the_ticket() -> None:
    from services.pipeline import cap_results_to_requested_best, matching_display_limit

    assert matching_display_limit({"matching_top": 15}) == 15
    assert matching_display_limit({"matching_top": 30}) == 30
    assert matching_display_limit({"matching_top": 60}) == 60
    assert matching_display_limit({}) == 30

    found_online = [
        {"job": {"title": f"Job {i}"}, "match": {"score_correspondance": i}}
        for i in range(200)
    ]
    rapide = cap_results_to_requested_best(found_online, {"matching_top": 15})
    assert len(rapide) == 15
    assert [entry["match"]["score_correspondance"] for entry in rapide] == list(
        range(199, 184, -1)
    )
    assert len(cap_results_to_requested_best(found_online, {"matching_top": 30})) == 30
    assert len(cap_results_to_requested_best(found_online, {"matching_top": 60})) == 60


def test_build_matching_results_returns_only_requested_best(monkeypatch) -> None:
    import services.pipeline as app_mod

    jobs = [
        {"title": f"Job {i}", "company": "Acme", "url": f"https://example.com/{i}"}
        for i in range(80)
    ]

    monkeypatch.setattr(
        app_mod,
        "rank_jobs_for_cv",
        lambda ranked_jobs, *args, **kwargs: ranked_jobs[: kwargs.get("top_n", len(ranked_jobs))],
    )
    monkeypatch.setattr(
        app_mod,
        "collect_parallel_llm_slots",
        lambda _n: [("groq", "k1"), ("groq", "k2")],
    )

    def fake_score(_cv_text, group, **_kwargs):
        return [
            {"score_correspondance": int(str(job["title"]).split()[-1]), "_fallback": True}
            for job in group
        ]

    monkeypatch.setattr(app_mod, "score_cv_against_jobs", fake_score)

    results, partial = app_mod.build_matching_results(
        jobs,
        "cv text",
        ["python"],
        top_n=25,
        pool_size=80,
    )
    assert len(results) == 25
    assert partial == 80
    scores = [int(entry["match"]["score_correspondance"]) for entry in results]
    assert scores == list(range(79, 54, -1))


def test_enqueue_rapide_stores_15_offers(sqlite_db) -> None:
    from auth import authenticate_user, register_user

    init_persistence_tables()
    ok, msg = register_user(
        "Jane Doe",
        "jane.rapide@example.com",
        "Secret123!",
        target_job_title="Developer",
        contract_type="CDI",
        experience_level="confirme",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, msg
    ok_login, _, user = authenticate_user("jane.rapide@example.com", "Secret123!")
    assert ok_login and user is not None
    job_id, err = enqueue_analysis_job(
        int(user["id"]),
        {
            "id": int(user["id"]),
            "full_name": "Jane Doe",
            "email": "jane.rapide@example.com",
            "target_job_title": "Developer",
            "contract_type": "CDI",
            "country": "France",
        },
        job_provider="adzuna",
        analysis_depth="rapide",
        cv_fingerprint="fp-rapide",
        cv_text="CV texte de Jane " * 10,
    )
    assert err == ""
    stored = get_analysis_job(job_id, int(user["id"]))
    assert stored is not None
    assert stored["analysis_depth"] == "rapide"
    assert int(stored["matching_pool"]) == 15
    assert int(stored["matching_top"]) == 15


def test_enqueue_etendu_stores_60_offers(sqlite_db) -> None:
    from auth import authenticate_user, register_user

    init_persistence_tables()
    ok, msg = register_user(
        "Jane Doe",
        "jane.etendu@example.com",
        "Secret123!",
        target_job_title="Developer",
        contract_type="CDI",
        experience_level="confirme",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, msg
    ok_login, _, user = authenticate_user("jane.etendu@example.com", "Secret123!")
    assert ok_login and user is not None
    job_id, err = enqueue_analysis_job(
        int(user["id"]),
        {
            "id": int(user["id"]),
            "full_name": "Jane Doe",
            "email": "jane.etendu@example.com",
            "target_job_title": "Developer",
            "contract_type": "CDI",
            "country": "France",
        },
        job_provider="adzuna",
        analysis_depth="etendu",
        cv_fingerprint="fp-etendu",
        cv_text="CV texte de Jane " * 10,
    )
    assert err == ""
    stored = get_analysis_job(job_id, int(user["id"]))
    assert stored is not None
    assert stored["analysis_depth"] == "etendu"
    assert int(stored["matching_pool"]) == 60
    assert int(stored["matching_top"]) == 60


def test_automatic_search_settings_replace_a_depth_no_longer_offered(sqlite_db) -> None:
    from auth import authenticate_user, register_user
    from persistence import get_notification_settings, save_notification_settings

    init_persistence_tables()
    assert register_user("Jane Doe", "jane@example.com", "Secret123!")[0]
    user_id = int(authenticate_user("jane@example.com", "Secret123!")[2]["id"])
    save_notification_settings(user_id, {"auto_search_depth": "complet"})
    assert get_notification_settings(user_id)["auto_search_depth"] == "etendu"


def test_one_company_does_not_take_most_places() -> None:
    from services.pipeline import rank_jobs_for_cv

    def job(company: str, title: str = "Développeur Python", skills: str = "") -> dict:
        return {"title": title, "company": company, "description": skills}

    jobs = [
        *(job("Grande", skills="python django") for _ in range(8)),
        *(job(f"Petite {n}") for n in range(4)),
        job("Autre", "Comptable", "python django"),
        *(job("N/A") for _ in range(4)),
    ]
    ranked = rank_jobs_for_cv(jobs, "python django", ["python", "django"], len(jobs), target_job_title="Développeur Python")
    companies = [entry["company"] for entry in ranked]
    assert companies[:3] == ["Grande"] * 3
    assert "Grande" not in companies[3:11]
    # Still before another job, and nothing is lost.
    assert companies[11:] == ["Grande"] * 5 + ["Autre"]
