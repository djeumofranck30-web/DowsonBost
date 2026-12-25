"""The analysis asks the AI as little as possible without losing any offer."""

from __future__ import annotations

import json
import re

import pytest

import services.cv_analysis as cv_analysis
import services.pipeline as pipeline
from services.ai_cache import load_ai_answers, save_ai_answers

PROFILE = {
    "target_job_title": "Data engineer",
    "contract_type": "CDI",
    "country": "France",
    "selected_countries": ["France"],
}


def _user(email: str) -> int:
    from auth import get_user_by_email, register_user

    ok, msg = register_user(
        "Jane Doe",
        email,
        "Secret123!",
        target_job_title="Data engineer",
        contract_type="CDI",
        experience_level="confirme",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, msg
    return int(get_user_by_email(email)["id"])


def _jobs(count: int, size: int = 400) -> list[dict]:
    return [
        {
            "title": f"Data engineer {i}",
            "company": f"Acme {i}",
            "location": "Paris",
            "description": f"Poste {i}. " + "Python SQL " * (size // 11),
            "url": f"https://example.com/{i}",
        }
        for i in range(count)
    ]


def _answer(user_prompt: str, *, skip: frozenset[int] = frozenset()) -> str:
    """Score each offer with the number found in its title; answers come shuffled."""
    items = []
    for number, title in re.findall(r"--- OFFRE (\d+) ---\nTitre : Data engineer (\d+)", user_prompt):
        if int(title) in skip:
            continue
        items.append(
            {
                "offre": int(number),
                "score_competences": int(title),
                "score_experiences": int(title),
                "score_titre": int(title),
                "score_localisation": int(title),
                "synthese_ats": f"offre {title}",
                "titre_cv_recommande": "Data engineer",
                "mots_cles_manquants": ["Spark"],
            }
        )
    return json.dumps({"resultats": items[::-1]})


@pytest.fixture()
def fake_ai(monkeypatch):
    calls: list[dict] = []

    def fake_direct(provider, system, user, *, api_key, max_tokens):
        calls.append({"key": api_key, "system": system, "user": user})
        return _answer(user)

    monkeypatch.setattr(cv_analysis, "call_llm_direct", fake_direct)
    monkeypatch.setattr(
        pipeline, "collect_parallel_llm_slots", lambda _n: [("gemini", "k1"), ("groq", "k2")]
    )
    return calls


def _match(jobs, user_id=None, **profile):
    return pipeline.build_matching_results(
        jobs,
        "CV Python SQL",
        ["python"],
        top_n=100,
        pool_size=100,
        target_job_title="Data engineer",
        user_profile={**PROFILE, "id": user_id, **profile},
    )


def test_offers_are_scored_in_groups_and_keep_their_own_score(sqlite_db, fake_ai) -> None:
    results, partial = _match(_jobs(30))
    assert len(fake_ai) == 5
    assert partial == 0
    assert len(results) == 30
    for entry in results:
        number = int(entry["job"]["title"].split()[-1])
        assert entry["match"]["score_correspondance"] == number
        assert entry["match"]["synthese_ats"] == f"offre {number}"
        assert entry["match"]["details_pending"] is True


def test_long_descriptions_make_smaller_groups() -> None:
    from constants import MATCH_BATCH_MAX_CHARS

    jobs = _jobs(7, size=5000)
    groups = cv_analysis.group_jobs_for_scoring(jobs)
    assert [index for group in groups for index in group] == list(range(7))
    assert max(len(group) for group in groups) * 5000 <= MATCH_BATCH_MAX_CHARS + 5000
    assert len(groups) > 2


def test_offer_missing_from_an_answer_is_asked_again_alone(monkeypatch) -> None:
    prompts: list[tuple[str, str]] = []

    def fake_direct(_provider, _system, user, *, api_key, max_tokens):
        prompts.append((api_key, user))
        return _answer(user, skip=frozenset({2}) if len(prompts) == 1 else frozenset())

    monkeypatch.setattr(cv_analysis, "call_llm_direct", fake_direct)
    scored = cv_analysis.score_cv_against_jobs(
        "CV", _jobs(4), slots=[("gemini", "k1"), ("groq", "k2")]
    )
    assert [m["score_correspondance"] for m in scored] == [0, 1, 2, 3]
    assert [key for key, _ in prompts] == ["k1", "k2"]
    assert prompts[1][1].count("--- OFFRE") == 1


def test_offer_without_any_answer_is_flagged(monkeypatch) -> None:
    def broken(*_args, **_kwargs):
        raise RuntimeError("429 quota")

    monkeypatch.setattr(cv_analysis, "call_llm_direct", broken)
    scored = cv_analysis.score_cv_against_jobs("CV", _jobs(2), slots=[("gemini", "k1")])
    assert all(match["_fallback"] for match in scored)


def test_second_analysis_only_pays_for_new_offers(sqlite_db, fake_ai) -> None:
    user_id = _user("jane.tokens@example.com")
    _match(_jobs(12), user_id)
    first = len(fake_ai)
    results, _ = _match(_jobs(13), user_id)
    assert len(results) == 13
    assert len(fake_ai) == first + 1
    assert fake_ai[-1]["user"].count("--- OFFRE") == 1
    assert "Data engineer 12" in fake_ai[-1]["user"]

    # Another profile changes the question, and candidates never share answers.
    _match(_jobs(12), user_id, skills_text="Rust")
    assert len(fake_ai) == first + 3
    _match(_jobs(12), _user("john.tokens@example.com"))
    assert len(fake_ai) == first + 5


def test_failed_scores_are_not_kept(sqlite_db, fake_ai, monkeypatch) -> None:
    user_id = _user("jane.failed@example.com")

    def broken(*_args, **_kwargs):
        raise RuntimeError("429")

    working = cv_analysis.call_llm_direct
    monkeypatch.setattr(cv_analysis, "call_llm_direct", broken)
    _, partial = _match(_jobs(3), user_id)
    assert partial == 3
    monkeypatch.setattr(cv_analysis, "call_llm_direct", working)
    _, partial = _match(_jobs(3), user_id)
    assert partial == 0


def test_cv_profile_and_plan_are_read_once(sqlite_db, monkeypatch) -> None:
    user_id = _user("jane.profile@example.com")
    calls = {"criteria": 0, "plan": 0}

    def fake_criteria(_cv):
        calls["criteria"] += 1
        return {"metier": "Data engineer", "competences_techniques": ["Python"]}

    def fake_plan(_title):
        calls["plan"] += 1
        return {"metier": "Data engineer", "variantes": ["Ingénieur data"]}

    monkeypatch.setattr(pipeline, "cached_extract_criteria", fake_criteria)
    monkeypatch.setattr(pipeline, "cached_build_job_search_plan", fake_plan)
    for _ in range(2):
        assert pipeline._criteria_for(user_id, "CV")["competences_techniques"] == ["Python"]
        assert pipeline._search_plan_for(user_id, "Data engineer")["variantes"] == ["Ingénieur data"]
    assert calls == {"criteria": 1, "plan": 1}
    pipeline._criteria_for(user_id, "CV modifié")
    assert calls["criteria"] == 2


def test_cache_is_erased_with_the_account(sqlite_db) -> None:
    from auth import delete_user_account
    from database import connect

    user_id = _user("jane.erase@example.com")
    save_ai_answers(user_id, {"k": {"a": 1}})
    assert load_ai_answers(user_id, ["k"]) == {"k": {"a": 1}}
    assert delete_user_account(user_id)[0]
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM ai_cache").fetchone()["n"] == 0


def _stored_offer(user_id: int, monkeypatch) -> int:
    from persistence import get_analysis, save_analysis

    results, _ = _match(_jobs(3), user_id)
    analysis_id = save_analysis(
        user_id,
        {
            "cv_text": "CV Python SQL",
            "criteria": {"metier": "Data engineer"},
            "user_profile": {**PROFILE, "id": user_id},
            "target_job_title": "Data engineer",
            "results": results,
        },
        cv_fingerprint="fp",
    )
    return int(get_analysis(user_id, analysis_id)["results"][0]["result_id"])


def test_full_report_is_written_once_and_keeps_the_scores(sqlite_db, fake_ai, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from api.main import app
    from api.security import create_access_token
    from auth import get_user_by_id

    email = "jane.report@example.com"
    user_id = _user(email)
    result_id = _stored_offer(user_id, monkeypatch)
    headers = {"Authorization": f"Bearer {create_access_token(get_user_by_id(user_id))}"}
    client = TestClient(app)

    reports = {"n": 0, "down": True}

    def fake_call_llm(_system, _user_prompt, *, max_tokens):
        reports["n"] += 1
        if reports["down"]:
            raise RuntimeError("Limite IA")
        return json.dumps(
            {
                "score_correspondance": 99,
                "modifications_cv": ["Ajouter Spark"],
                "analyse_competences": {"manquantes": ["Spark"]},
            }
        )

    monkeypatch.setattr(cv_analysis, "call_llm", fake_call_llm)
    failed = client.post(f"/results/{result_id}/analysis", headers=headers)
    assert failed.status_code == 502
    assert "Limite IA" in failed.json()["detail"]

    reports.update(n=0, down=False)
    for _ in range(2):
        body = client.post(f"/results/{result_id}/analysis", headers=headers).json()
        assert body["match"]["modifications_cv"] == ["Ajouter Spark"]
        assert body["match"]["score_correspondance"] == 2
        assert "details_pending" not in body["match"]
    assert reports["n"] == 1
    stored = client.get(f"/results/{result_id}", headers=headers).json()
    assert stored["match"]["modifications_cv"] == ["Ajouter Spark"]

    # The next analysis finds the full report again.
    again, _ = _match(_jobs(3), user_id)
    assert again[0]["match"]["modifications_cv"] == ["Ajouter Spark"]

    other = _user("john.report@example.com")
    stranger = {"Authorization": f"Bearer {create_access_token(get_user_by_id(other))}"}
    assert client.post(f"/results/{result_id}/analysis", headers=stranger).status_code == 404
