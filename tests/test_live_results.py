"""Offers shown before the AI has rated them, and the first ranking without AI."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from auth import authenticate_user, register_user
from database import connect
from persistence import (
    best_open_offers,
    get_analysis_result,
    list_analyses,
    list_dashboard_results,
    update_application_status,
)
from services import analysis_worker, match_details, quick_ranking
from services.analysis_queue import claim_next_analysis_job, enqueue_analysis_job, get_analysis_job
from services.live_results import LiveResults, analysis_status
from services.offer_store import BOARD, replace_offers

CV = "Développeur Python, Django et SQL. " * 10


def offer(name: str, title: str = "Développeur Python", **fields) -> dict:
    return {
        "title": title,
        "company": f"Entreprise {name}",
        "location": "Paris, 75001, France",
        "url": f"https://exemple.test/{name}",
        "description": "CDI, Python et Django.",
        "contract_type": "CDI",
        "source": "Site carrière",
        "published_at": datetime.now(timezone.utc).isoformat(),
        **fields,
    }


def rated(job: dict, score: int) -> dict:
    return {"job": job, "match": {"score_correspondance": score, "details_pending": True}}


@pytest.fixture
def candidate(sqlite_db, monkeypatch) -> int:
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    ok, message = register_user(
        "Jane Doe",
        "jane@example.com",
        "Secret123!",
        target_job_title="Développeur Python",
        contract_type="CDI",
        experience_level="confirme",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, message
    return int(authenticate_user("jane@example.com", "Secret123!")[2]["id"])


def ask(user_id: int, **fields) -> int:
    from auth import get_user_by_id

    job_id, error = enqueue_analysis_job(
        user_id,
        dict(get_user_by_id(user_id)),
        job_provider="all",
        analysis_depth="rapide",
        cv_fingerprint="fp",
        cv_text=CV,
        **fields,
    )
    assert not error
    return job_id


def shown(user_id: int, analysis_id: int) -> list[tuple[str, int, bool]]:
    return [
        (row["job"]["company"][-1], row["score"], row["match"]["score_pending"])
        for row in list_dashboard_results(user_id, analysis_id=analysis_id)
    ]


def header(**fields) -> dict:
    return {"cv_text": CV, "target_job_title": "Développeur Python", "job_provider": "all", **fields}


def test_offers_are_shown_then_rated_little_by_little(candidate) -> None:
    ticket_id = ask(candidate)
    live = LiveResults(claim_next_analysis_job())
    a, b, c = offer("A"), offer("B"), offer("C")
    live.show(header(), [a, b, c])
    analysis_id = get_analysis_job(ticket_id)["analysis_id"]
    assert analysis_status(candidate, analysis_id) == "scoring"
    assert shown(candidate, analysis_id) == [("A", 0, True), ("B", 0, True), ("C", 0, True)]

    live.rate([rated(b, 70)])
    assert shown(candidate, analysis_id) == [("B", 70, False), ("A", 0, True), ("C", 0, True)]
    # Neither the home page nor the e-mails use an analysis that is not finished.
    assert best_open_offers(candidate) == []

    found = live.finish(
        header(results=[rated({**c, "recruiter_email": "rh@c.test"}, 90), rated(b, 70), rated(a, 10)], jobs_found=3)
    )
    assert found == analysis_id
    assert analysis_status(candidate, analysis_id) == "completed"
    assert shown(candidate, analysis_id) == [("C", 90, False), ("B", 70, False), ("A", 10, False)]
    assert list_dashboard_results(candidate, analysis_id=analysis_id)[0]["job"]["recruiter_email"] == "rh@c.test"
    assert [row["job"]["company"][-1] for row in best_open_offers(candidate)] == ["C", "B", "A"]
    assert len(list_analyses(candidate)) == 1


def test_what_the_candidate_did_meanwhile_is_kept(candidate) -> None:
    ask(candidate)
    live = LiveResults(claim_next_analysis_job())
    a, b, c = offer("A"), offer("B"), offer("C")
    live.show(header(), [a, b])
    analysis_id = list_analyses(candidate)[0]["id"]
    first = list_dashboard_results(candidate, analysis_id=analysis_id)[0]
    update_application_status(candidate, first["result_id"], "applied")

    # The analysis keeps neither A nor B: only the offer applied to stays.
    live.show(header(), [c])
    live.finish(header(results=[rated(c, 50)]))
    assert shown(candidate, analysis_id) == [("C", 50, False), ("A", 0, True)]
    assert get_analysis_result(candidate, first["result_id"])["application_status"] == "applied"


def test_report_opened_before_the_score_gives_it(candidate, monkeypatch) -> None:
    ask(candidate)
    live = LiveResults(claim_next_analysis_job())
    job = offer("A")
    live.show(header(), [job])
    row = list_dashboard_results(candidate, analysis_id=list_analyses(candidate)[0]["id"])[0]
    monkeypatch.setattr(
        match_details, "match_cv_to_job", lambda *a, **k: {"score_correspondance": 64, "conseils": ["Citer Django"]}
    )
    match_details.ensure_match_details(candidate, get_analysis_result(candidate, row["result_id"]))
    live.rate([rated(job, 20)])
    result = get_analysis_result(candidate, row["result_id"])
    assert (result["score"], result["match"]["conseils"]) == (64, ["Citer Django"])


def test_failed_analysis_removes_its_first_ranking(candidate, monkeypatch) -> None:
    ticket_id = ask(candidate)

    def pipeline(*_args, live, **_kwargs):
        live.show(header(), [offer("A")])
        assert list_analyses(candidate)
        raise RuntimeError("Aucune clé IA")

    monkeypatch.setattr("services.pipeline.run_cv_analysis_pipeline", pipeline)
    assert analysis_worker.process_next_analysis_job()
    ticket = get_analysis_job(ticket_id)
    assert (ticket["status"], ticket["analysis_id"]) == ("failed", None)
    assert list_analyses(candidate) == []


def test_waiting_candidate_sees_the_offers_collected_in_advance(candidate, monkeypatch) -> None:
    replace_offers(
        "greenhouse:x",
        BOARD,
        "X",
        [
            offer("A"),
            offer("B", title="Développeur Python Django"),
            offer("C", title="Comptable"),
            offer("D", location="Lyon, 69001, France"),
            offer("E", contract_type="Stage", description="Stage de 6 mois", title="Stage développeur Python"),
        ],
    )
    monkeypatch.setattr("services.llm.call_llm", lambda *a, **k: pytest.fail("no AI here"))
    ticket_id = ask(candidate)
    assert quick_ranking.preview_next_analysis()
    ticket = get_analysis_job(ticket_id)
    assert ticket["status"] == "queued"  # its turn has not come, yet there are offers to see
    assert {name for name, _score, _pending in shown(candidate, ticket["analysis_id"])} == {"A", "B"}
    assert not quick_ranking.preview_next_analysis()

    # The analysis completes the same page: B is no longer online, F was found by another engine.
    live = LiveResults(claim_next_analysis_job())
    live.show(header(), [offer("F"), offer("A", description="Texte complet")])
    assert {name for name, _s, _p in shown(candidate, ticket["analysis_id"])} == {"A", "F"}
    rows = list_dashboard_results(candidate, analysis_id=ticket["analysis_id"])
    texts = {get_analysis_result(candidate, row["result_id"])["job"]["description"] for row in rows}
    assert "Texte complet" in texts
    assert not any(row["job"].get("already_seen") for row in rows)


def test_first_ranking_never_replaces_the_analysis(candidate) -> None:
    replace_offers("greenhouse:x", BOARD, "X", [offer("A")])
    ask(candidate)
    ticket = quick_ranking._claim_ticket()
    LiveResults(claim_next_analysis_job()).show(header(), [offer("B")])
    assert not LiveResults(ticket).open(header(), [offer("A")])
    (analysis,) = list_analyses(candidate)
    assert [row[0] for row in shown(candidate, analysis["id"])] == ["B"]


def test_no_company_fills_the_first_ranking(candidate) -> None:
    many = [offer(f"{n}", company="Grande entreprise") for n in range(12)]
    replace_offers("greenhouse:x", BOARD, "X", [*many, offer("A")])
    ask(candidate)
    quick_ranking.preview_next_analysis()
    companies = [row["job"]["company"] for row in list_dashboard_results(
        candidate, analysis_id=list_analyses(candidate)[0]["id"]
    )]
    assert (companies.count("Grande entreprise"), companies.count("Entreprise A")) == (8, 1)


def test_automatic_or_empty_store_gives_no_first_ranking(candidate) -> None:
    ask(candidate, trigger_source="auto")
    assert not quick_ranking.preview_next_analysis()
    with connect() as conn:
        conn.execute("UPDATE analysis_jobs SET trigger_source = 'ui'")
    assert quick_ranking.preview_next_analysis()
    assert list_analyses(candidate) == []
