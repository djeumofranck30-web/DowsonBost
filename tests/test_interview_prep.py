"""Interview questions of one offer: one AI call, stored with the offer."""

from __future__ import annotations

import json

import pytest

from database import connect
from services.interview_prep import InterviewPrepUnavailable, write_interview_prep
from services.llm_usage import record_llm_usage
from tests.test_applying_api import _setup

ANSWER = json.dumps(
    {
        "questions": [
            {"question": "Parlez-moi de vous.", "conseil": "Résumer.", "reponse": "Je code en Python."},
            {"question": "Sans réponse", "conseil": "", "reponse": ""},
            "illisible",
        ],
        "a_poser": ["Quelle équipe ?", 3],
    }
)


def test_preparation_is_written_once_then_read_back(monkeypatch, sqlite_db):
    import api.applying as applying

    prompts = []

    def fake_llm(system, prompt, **_kwargs):
        prompts.append(prompt)
        record_llm_usage(provider="groq", total_tokens=10)
        return f"```json\n{ANSWER}\n```"

    monkeypatch.setattr(applying, "call_llm", fake_llm)
    client, user, result_id = _setup("prep@example.com")
    assert client.get(f"/results/{result_id}").json()["interview_prep"] is None

    first = client.post(f"/results/{result_id}/interview", json={})
    assert first.status_code == 200, first.text
    assert first.json() == {
        "questions": [{"question": "Parlez-moi de vous.", "advice": "Résumer.", "answer": "Je code en Python."}],
        "to_ask": ["Quelle équipe ?"],
    }
    assert "CV de Jane : Python, Django" in prompts[0] and "Acme" in prompts[0]

    assert client.post(f"/results/{result_id}/interview", json={}).json() == first.json()
    assert client.get(f"/results/{result_id}").json()["interview_prep"] == first.json()
    assert len(prompts) == 1
    client.post(f"/results/{result_id}/interview", json={"regenerate": True})
    assert len(prompts) == 2
    assert "DÉJÀ PRÉPARÉES" not in prompts[0]
    assert "Parlez-moi de vous." in prompts[1]
    with connect() as conn:
        owners = {row["user_id"] for row in conn.execute("SELECT user_id FROM llm_usage").fetchall()}
    assert owners == {user["id"]}


def test_failed_preparation_keeps_the_previous_one(monkeypatch, sqlite_db):
    import api.applying as applying

    client, _, result_id = _setup("prep-fail@example.com")
    monkeypatch.setattr(applying, "call_llm", lambda *a, **k: ANSWER)
    kept = client.post(f"/results/{result_id}/interview", json={}).json()
    monkeypatch.setattr(applying, "call_llm", lambda *a, **k: "désolé")
    failed = client.post(f"/results/{result_id}/interview", json={"regenerate": True})
    assert failed.status_code == 502
    assert "Préparation impossible" in failed.json()["detail"]
    assert client.get(f"/results/{result_id}").json()["interview_prep"] == kept


def test_other_candidates_cannot_prepare_this_offer(monkeypatch, sqlite_db):
    import api.applying as applying

    monkeypatch.setattr(applying, "call_llm", lambda *a, **k: pytest.fail("AI must not be called"))
    _, _, result_id = _setup("prep-owner@example.com")
    stranger, _, _ = _setup("prep-stranger@example.com")
    assert stranger.post(f"/results/{result_id}/interview", json={}).status_code == 404


def test_answers_follow_the_candidate_language():
    seen = []

    def fake_llm(_system, prompt, **_kwargs):
        seen.append(prompt)
        return ANSWER

    write_interview_prep("CV", {"title": "Dev"}, {}, {"preferred_language": "en"}, llm_call=fake_llm)
    assert "anglais" in seen[0]
    with pytest.raises(InterviewPrepUnavailable):
        write_interview_prep("CV", {}, {}, {}, llm_call=lambda *a, **k: '{"questions": []}')
